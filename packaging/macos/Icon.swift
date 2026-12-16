// Render the same vector mark used by the browser at every AppKit icon size.
import AppKit
import Foundation

guard CommandLine.arguments.count == 3,
      let source = try? String(contentsOfFile: CommandLine.arguments[1], encoding: .utf8) else {
    fatalError("无法加载 web/public/mark.svg")
}
let svg = source.replacingOccurrences(of: "<svg ", with: "<svg width=\"1024\" height=\"1024\" ")
guard let mark = NSImage(data: Data(svg.utf8)) else {
    fatalError("无法加载 web/public/mark.svg")
}
let output = URL(fileURLWithPath: CommandLine.arguments[2], isDirectory: true)
try FileManager.default.createDirectory(at: output, withIntermediateDirectories: true)
for size in [16, 32, 128, 256, 512] {
    for scale in [1, 2] {
        let pixels = size * scale
        let length = CGFloat(pixels)
        let bitmap = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: pixels, pixelsHigh: pixels,
                                      bitsPerSample: 8, samplesPerPixel: 4, hasAlpha: true,
                                      isPlanar: false, colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0)!
        NSGraphicsContext.saveGraphicsState()
        let context = NSGraphicsContext(bitmapImageRep: bitmap)!
        NSGraphicsContext.current = context
        context.imageInterpolation = .high
        context.shouldAntialias = true
        let pad = max(1, length * 0.076)
        let frame = NSRect(x: pad, y: pad, width: length - 2 * pad, height: length - 2 * pad)
        mark.draw(in: frame, from: .zero, operation: .sourceOver, fraction: 1)
        context.flushGraphics()
        NSGraphicsContext.restoreGraphicsState()
        let name = "icon_\(size)x\(size)" + (scale == 2 ? "@2x" : "") + ".png"
        try bitmap.representation(using: .png, properties: [:])!.write(to: output.appendingPathComponent(name))
    }
}
