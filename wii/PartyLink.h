// SPDX-License-Identifier: GPL-2.0-or-later
// Local host interface. All operations are synchronous at emulated VI boundaries.
#pragma once
#include <array>
#include <cstdlib>
#include <sys/socket.h>
#include "AudioCommon/SoundStream.h"
#include "Core/HW/Memmap.h"
#include "Core/HW/Wiimote.h"
#include "Core/State.h"
#include "InputCommon/ControllerEmu/ControllerEmu.h"
#include "InputCommon/InputConfig.h"
#include "VideoCommon/AbstractGfx.h"
#include "VideoCommon/AbstractStagingTexture.h"
#include "VideoCommon/AbstractTexture.h"
#include "VideoCommon/Present.h"
#include "VideoCommon/VideoEvents.h"

class PartyLink
{
  Core::System& system = Core::System::GetInstance();
  int fd = -1;
  u32 remaining = 0, buttons = 0;
  float x = 0, y = 0;
  std::vector<s16> audio;
  Common::EventHook hook;

  void send_bytes(const void* data, size_t size)
  {
    auto ptr = static_cast<const char*>(data);
    while (size)
    {
      const auto n = write(fd, ptr, size);
      if (n <= 0) std::_Exit(0);
      size -= n;
      ptr += n;
    }
  }
  void receive(void* data, size_t size)
  {
    if (recv(fd, data, size, MSG_WAITALL) != static_cast<ssize_t>(size)) std::_Exit(0);
  }
  void reply(u32 n = 0, const void* data = nullptr)
  {
    send_bytes(&n, 4);
    if (n) send_bytes(data, n);
  }
  void picture()
  {
    if (!g_presenter || !g_presenter->m_xfb_entry) return reply();
    auto& src = g_presenter->m_xfb_entry->texture;
    auto rect = g_presenter->m_xfb_rect;
    const u32 w = rect.GetWidth(), h = rect.GetHeight();
    if (!w || !h || w > 2048 || h > 2048) return reply();
    auto tex = g_gfx->CreateStagingTexture(StagingTextureType::Readback,
        TextureConfig(w, h, 1, 1, 1, AbstractTextureFormat::RGBA8, 0, AbstractTextureType::Texture_2DArray));
    if (!tex) return reply();
    tex->CopyFromTexture(src.get(), rect, 0, 0, tex->GetRect());
    tex->Flush();
    std::vector<u32> pixels(2+w*h);
    pixels[0] = w; pixels[1] = h;
    tex->ReadTexels(tex->GetRect(), pixels.data()+2, w*4);
    reply(pixels.size()*4, pixels.data());
  }
  // Read suspended game tasks together, while the VI clock is stopped.
  void board_tasks()
  {
    auto& m = system.GetMemory();
    auto word = [&](u32 p) -> u32 {
      if ((p & 3) || !((p >= 0x80000000 && p < 0x81800000) ||
                        (p >= 0x90000000 && p < 0x94000000))) return 0;
      auto q = m.GetPointerForRange(p & 0x3fffffff, 4);
      if (!q) return 0;
      return (u32(q[0])<<24) | (u32(q[1])<<16) | (u32(q[2])<<8) | q[3];
    };
    // The Wii loader relocates the board module depending on display mode.
    // Include the load address so older clients' fixed ranges cannot silently
    // omit the investment menu when running in 4:3.
    const u32 module = word(0x800030c8);
    std::vector<u32> pairs{0, module};
    auto task = word(0x802cdef4);
    for (int i=0; task && i<160; ++i, task=word(task))
    {
      auto sp = word(task+56);
      for (int j=0; sp && j<20; ++j)
      {
        auto pc = word(sp+4);
        if (pc >= module && pc - module < 0x1c0000)
        {
          pairs.push_back(pc);
          pairs.push_back(sp);
        }
        auto next = word(sp);
        if (next <= sp) break;
        sp = next;
      }
    }
    reply(pairs.size()*4, pairs.data());
  }
  void tick()
  {
    if (auto stream = system.GetSoundStream())
    {
      auto mixer = stream->GetMixer();
      mixer->SetSampleRate(48000);
      if (audio.size() >= 96000) audio.clear();
      size_t offset = audio.size();
      audio.resize(offset+1600);
      mixer->Mix(audio.data()+offset, 800);
    }
    if (remaining && --remaining) return;
    reply();
    for (;;)
    {
      std::array<u32,3> req;
      receive(req.data(),12);
      auto [cmd,a,b] = req;
      if (cmd == 1 && a && a <= 36000)
      {
        remaining = a;
        buttons = b;
        receive(&x,4); receive(&y,4);
        return;
      }
      if (cmd == 2 || cmd == 3)
      {
        auto& m = system.GetMemory();
        u8* ptr=m.GetPointerForRange(a,b);
        if (!ptr || !b || b > 67108864) std::_Exit(2);
        if (cmd == 2) reply(b,ptr);
        else { receive(ptr,b); reply(); }
      }
      else if (cmd == 8) board_tasks();
      else if (cmd == 4) picture();
      else if (cmd == 5) { reply(audio.size()*2,audio.data()); audio.clear(); }
      else if (cmd == 6 || cmd == 7)
      {
        if (!a || a > 4096) std::_Exit(2);
        std::string path(a,0); receive(path.data(),a);
        if (cmd == 6) State::SaveAs(system,path);
        else State::LoadAs(system,path);
        reply();
      }
      else std::_Exit(0);
    }
  }
public:
  PartyLink()
  {
    const char* var=std::getenv("PARTY_WATCH_FD");
    if (!var) std::_Exit(2);
    fd=std::atoi(var);
    Wiimote::GetConfig()->GetController(0)->SetInputOverrideFunction(
      [this](std::string_view group, std::string_view key, ControlState)->std::optional<ControlState>{
        if (group=="IR") return key=="X" ? x : y;
        if (group=="Buttons" || group=="D-Pad")
        {
          constexpr std::string_view keys[]={"A","B","1","2","-","+","Up","Down","Left","Right"};
          for (int i=0;i<10;i++) if (key==keys[i]) return (buttons >> i) & 1;
          return 0;
        }
        return {};
      });
    hook=system.GetVideoEvents().vi_end_field_event.Register([this]{tick();});
  }
};
