import AppKit
// Cuts a 2:3 poster without lettering out of each wide still. usage: plain <stills dir> <out dir> <crops.json>
let a = CommandLine.arguments
let centres = try JSONSerialization.jsonObject(with: Data(contentsOf: URL(fileURLWithPath: a[3]))) as! [String: Double]
try FileManager.default.createDirectory(atPath: a[2], withIntermediateDirectories: true)
for f in try FileManager.default.contentsOfDirectory(atPath: a[1]).sorted() {
    guard let centre = centres[String(f.split(separator: "-")[0])],
          let src = NSImage(contentsOfFile: a[1] + "/" + f)?.cgImage(forProposedRect: nil, context: nil, hints: nil) else { continue }
    let h = CGFloat(src.height), w = h * 2 / 3
    let x = min(max(CGFloat(centre) * CGFloat(src.width) - w / 2, 0), CGFloat(src.width) - w)
    guard let cut = src.cropping(to: CGRect(x: x, y: 0, width: w, height: h)) else { continue }
    let rep = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: 800, pixelsHigh: 1200, bitsPerSample: 8, samplesPerPixel: 4, hasAlpha: true, isPlanar: false, colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0)!
    let ctx = NSGraphicsContext(bitmapImageRep: rep)!
    ctx.cgContext.interpolationQuality = .high
    ctx.cgContext.draw(cut, in: CGRect(x: 0, y: 0, width: 800, height: 1200))
    try rep.representation(using: .jpeg, properties: [.compressionFactor: 0.85])!.write(to: URL(fileURLWithPath: a[2] + "/" + f))
}
