// Headless libretro frontend for Mupen64Plus-Next, software RDP only.
#include <stdint.h>
#include <stdio.h>
#include <stdbool.h>
#include <string.h>
#include <stdlib.h>
#include <dlfcn.h>
#include <stdarg.h>

typedef struct {const char *path; const void *data; size_t size; const char *meta;} Game;
typedef struct {const char *key; const char *value;} Variable;
static uint32_t image[1024 * 1024];
static unsigned width,height,format,buttons;
static unsigned input_ports = 1;
static void (*controller)(unsigned,unsigned);
void pads(unsigned count,unsigned mask){
    for(unsigned i=0;i<4;i++)controller(i,i<count);
    input_ports=mask;
}
void route_pad(unsigned mask){input_ports=mask;}
static short axes[2];
static const char *dir;
static void (*run)(void);
static void *(*memory)(unsigned);
static size_t (*memsize)(unsigned);
static size_t (*state_size)(void);
static bool (*serialize)(void *,size_t);
static bool (*unserialize)(const void *,size_t);
static bool shutdown;
static void logmsg(int level,const char *fmt,...) {
    if (level<2 && !getenv("PARTY_DEBUG")) return;
    va_list a;
    va_start(a,fmt);
    vfprintf(stderr,fmt,a);
    va_end(a);
}
static bool environment(unsigned c,void *p) {
    switch(c) {
    case 7: shutdown=true; return true;
    case 9: case 31: *(const char **)p=dir; return true;
    case 10: format=*(unsigned*)p; return format==1;
    case 15: {
        Variable *v=p;
        if(!strcmp(v->key,"mupen64plus-rdp-plugin")) v->value="angrylion";
        else if(!strcmp(v->key,"mupen64plus-rsp-plugin")) v->value="parallel";
        else if(!strcmp(v->key,"mupen64plus-cpucore")) v->value="cached_interpreter";
        else if(!strcmp(v->key,"mupen64plus-astick-sensitivity")) v->value="100";
        else if(!strcmp(v->key,"mupen64plus-angrylion-multithread")) v->value="2";
        else if(!strcmp(v->key,"mupen64plus-angrylion-vioverlay")) v->value="Unfiltered";
        else if(!strcmp(v->key,"mupen64plus-CountPerOp")) v->value="0";
        else {v->value=NULL;return false;}
        return true;
    }
    case 16: case 11: case 18: case 35: return true;
    case 17: *(bool*)p=false;return true;
    case 27: *(void (**)(int,const char*,...))p=logmsg;return true;
    case 47: *(unsigned*)p=3;return true;
    case 51: return true;
    }
    return false;
}
static void video(const void *data,unsigned w,unsigned h,size_t pitch) {
    if (!data || data==(void*)-1 || w*h>1024*1024 || format!=1) return;
    width=w; height=h;
    for(unsigned y=0;y<h;y++) memcpy(image+y*w,(const char*)data+y*pitch,w*4);
}
// Expose one retro_run's own stereo samples. No microphone or desktop capture.
static int16_t pcm[65536];
static size_t samples;
static double rate;
static void audio(int16_t l,int16_t r){
    if (samples+2<=65536){pcm[samples++]=l; pcm[samples++]=r;}
}
static size_t batch(const int16_t *a,size_t n){
    if (a && n && n<=(65536-samples)/2) {
        memcpy(pcm+samples,a,n*4); samples+=2*n;
    }
    return n;
}
void *sound(unsigned *bytes){*bytes=samples*2;return pcm;}
double frequency(void){return rate;}
static void poll_input(void){}
static int16_t input(unsigned port,unsigned device,unsigned idx,unsigned id){
    if (port>=4 || !(input_ports & (1u<<port))) return 0;
    if(device==5 && idx==0 && id<2) return axes[id];
    if(device==5 && idx==1 && id<2) {
        if (id==0) return (buttons & (1u<<16)) ? -32767 : (buttons & (1u<<17)) ? 32767 : 0;
        return (buttons & (1u<<18)) ? -32767 : (buttons & (1u<<19)) ? 32767 : 0;
    }
    if(device==1) return id==256 ? buttons : id<16 && (buttons & (1u<<id));
    return 0;
}
#define LOAD(dest,name) if(!(dest=dlsym(lib,"retro_" #name))) return dlerror()
#define SET(name,cb) do{void (*fn)(__typeof__(&cb));LOAD(fn,set_##name);fn(cb);}while(0)
const char *boot(const char *path,const char *folder,const char *rom,const void *data,size_t len){
    void *lib=dlopen(path,RTLD_NOW|RTLD_LOCAL);
    if(!lib)return dlerror();
    dir=folder;
    void (*init)(void);
    bool (*load)(const Game*);
    LOAD(init,init); LOAD(load,load_game); LOAD(controller,set_controller_port_device);
    LOAD(run,run); LOAD(memory,get_memory_data);LOAD(memsize,get_memory_size);
    LOAD(state_size,serialize_size);LOAD(serialize,serialize);LOAD(unserialize,unserialize);
    SET(environment,environment); SET(video_refresh,video);
    SET(audio_sample,audio);SET(audio_sample_batch,batch);
    SET(input_poll,poll_input);SET(input_state,input);
    init();
    Game info={rom,data,len,NULL};
    if(!load(&info)) return "Mupen64Plus failed to load game";
    struct AV {unsigned w,h,mw,mh;float aspect;double fps,hz;} info_av={0};
    void (*get_av)(struct AV*);
    LOAD(get_av,get_system_av_info);
    get_av(&info_av);
    rate=info_av.hz;
    controller(0,1);
    for(int i=1;i<4;i++) controller(i,0);
    return NULL;
}
int step(int mask,int x,int y){
    buttons=mask;axes[0]=x;axes[1]=y;
    samples=0;
    run();
    return !shutdown;
}
void *ram(void){return memsize(2)>=4194304?memory(2):NULL;}
void *pixels(int *w,int *h){*w=width;*h=height;return image;}
size_t capacity(void){return state_size();}
int checkpoint(void *buf,size_t size,int load){
    return load?unserialize(buf,size):serialize(buf,size);
}

// Refresh the spectator frame immediately after loading, without adding input.
void restore_pixels(const uint8_t *rgb) {
    width=960; height=720;
    for(unsigned i=0;i<width*height;i++)
        image[i]=((uint32_t)rgb[3*i]<<16)|((uint32_t)rgb[3*i+1]<<8)|rgb[3*i+2];
}
