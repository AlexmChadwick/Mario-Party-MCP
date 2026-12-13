import AppKit

func color(_ h: Int) -> NSColor {
  NSColor(
    srgbRed: CGFloat(h >> 16 & 255) / 255, green: CGFloat(h >> 8 & 255) / 255,
    blue: CGFloat(h & 255) / 255, alpha: 1)
}
let ink = color(0x182347)
func tile(
  _ x: CGFloat, _ y: CGFloat, _ w: CGFloat, _ radius: CGFloat, _ fill: NSColor,
  _ border: CGFloat = 0
) {
  let p = NSBezierPath(
    roundedRect: NSRect(x: x, y: y, width: w, height: w), xRadius: radius, yRadius: radius)
  fill.setFill()
  p.fill()
  if border > 0 {
    ink.setStroke()
    p.lineWidth = border
    p.stroke()
  }
}
func star(_ x: CGFloat, _ y: CGFloat, _ r: CGFloat) {
  let p = NSBezierPath()
  p.move(to: NSPoint(x: x, y: y + r))
  for i in 1...8 {
    let a = CGFloat(i) * CGFloat.pi / 4
    let len = i % 2 == 0 ? r : r * 0.33
    p.line(to: NSPoint(x: x + sin(a) * len, y: y + cos(a) * len))
  }
  p.close()
  color(0xffdd62).setFill()
  p.fill()
}
func make(_ size: Int, _ url: URL) {
  let image = NSBitmapImageRep(
    bitmapDataPlanes: nil, pixelsWide: size, pixelsHigh: size, bitsPerSample: 8, samplesPerPixel: 4,
    hasAlpha: true, isPlanar: false, colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0)!
  NSGraphicsContext.saveGraphicsState()
  NSGraphicsContext.current = NSGraphicsContext(bitmapImageRep: image)
  let t = NSAffineTransform()
  t.scale(by: CGFloat(size) / 1024)
  t.concat()
  let base = NSBezierPath(
    roundedRect: NSRect(x: 80, y: 80, width: 864, height: 864), xRadius: 196, yRadius: 196)
  NSGradient(starting: color(0x182049), ending: color(0x475bc6))!.draw(in: base, angle: 90)
  star(773, 758, 111)
  star(822, 590, 45)
  star(207, 242, 72)
  let rt = NSAffineTransform()
  rt.translateX(by: 501, yBy: 516)
  rt.rotate(byDegrees: 14)
  rt.concat()
  tile(-246, -284, 492, 106, color(0xbb3046), 27)
  tile(-246, -237, 492, 106, color(0xff6151), 27)
  for (x, y) in [(-127, 130), (127, 130), (0, 0), (-127, -130), (127, -130)] {
    tile(CGFloat(x) - 50, CGFloat(y) - 43, 100, 50, .white)
  }
  NSGraphicsContext.restoreGraphicsState()
  try! image.representation(using: .png, properties: [:])!.write(to: url)
}
let folder = URL(fileURLWithPath: ".local/studio/PartyWatch.iconset")
try! FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
for n in [16, 32, 128, 256, 512] {
  for k in [1, 2] {
    make(n * k, folder.appendingPathComponent("icon_\(n)x\(n)" + (k == 1 ? "" : "@2x") + ".png"))
  }
}
