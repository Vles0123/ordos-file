// Draw the same vector paths as ui/mark.svg, with transparent macOS margins.
import AppKit
import CoreGraphics
import Foundation

func rgba(_ value:Int,_ alpha:CGFloat=1) -> CGColor {
    let r=CGFloat((value >> 16) & 255)/255, g=CGFloat((value >> 8) & 255)/255, b=CGFloat(value & 255)/255
    return CGColor(red:r,green:g,blue:b,alpha:alpha)
}
func draw(_ px:Int, _ file:URL, margin:CGFloat) throws {
    let image=NSBitmapImageRep(bitmapDataPlanes:nil,pixelsWide:px,pixelsHigh:px,bitsPerSample:8,samplesPerPixel:4,hasAlpha:true,isPlanar:false,colorSpaceName:.deviceRGB,bytesPerRow:0,bitsPerPixel:0)!
    let context=NSGraphicsContext(bitmapImageRep:image)!.cgContext
    let size=CGFloat(px)
    context.translateBy(x:size*margin, y:size*(1-margin))
    let scale=size*(1-2*margin)/44
    context.scaleBy(x:scale,y:-scale)
    context.setAllowsAntialiasing(true)
    context.setShouldAntialias(true)
    let boundary=CGPath(roundedRect:CGRect(x:1,y:1,width:42,height:42),cornerWidth:12.5,cornerHeight:12.5,transform:nil)
    context.addPath(boundary)
    context.clip()
    let gradient=CGGradient(colorsSpace:CGColorSpaceCreateDeviceRGB(),colors:[rgba(0x8073ff),rgba(0x4848d9)] as CFArray,locations:[0,1])!
    context.drawLinearGradient(gradient,start:CGPoint(x:5,y:0),end:CGPoint(x:39,y:44),options:[.drawsBeforeStartLocation,.drawsAfterEndLocation])
    context.setLineWidth(4);context.setLineCap(.round);context.setLineJoin(.round)
    context.setStrokeColor(rgba(0xffffff))
    context.move(to:CGPoint(x:11,y:29))
    context.addLine(to:CGPoint(x:11,y:15))
    context.addCurve(to:CGPoint(x:14.5,y:13.6),control1:CGPoint(x:11,y:13.1),control2:CGPoint(x:13.2,y:12.1))
    context.addLine(to:CGPoint(x:28.5,y:30))
    context.addCurve(to:CGPoint(x:33,y:28.5),control1:CGPoint(x:30,y:31.8),control2:CGPoint(x:33,y:30.8))
    context.addLine(to:CGPoint(x:33,y:15))
    context.strokePath()
    context.setStrokeColor(rgba(0xffffff,0.65))
    context.move(to:CGPoint(x:12,y:30));context.addLine(to:CGPoint(x:18.6,y:22.5))
    context.move(to:CGPoint(x:25.4,y:21.5));context.addLine(to:CGPoint(x:32,y:14));context.strokePath()
    context.setFillColor(rgba(0xffffff))
    for p in [CGPoint(x:11,y:30),CGPoint(x:33,y:14)] {
        context.fillEllipse(in:CGRect(x:p.x-3.2,y:p.y-3.2,width:6.4,height:6.4))
    }
    try image.representation(using:.png,properties:[:])!.write(to:file)
}
let root=URL(fileURLWithPath:CommandLine.arguments[1],isDirectory:true)
let dir=root.appendingPathComponent("NexusDesk.iconset")
try FileManager.default.createDirectory(at:dir,withIntermediateDirectories:true)
for p in [16,32,128,256,512] {
    try draw(p,dir.appendingPathComponent("icon_\(p)x\(p).png"),margin:0.068)
    try draw(2*p,dir.appendingPathComponent("icon_\(p)x\(p)@2x.png"),margin:0.068)
}
for p in [16,24,32,48,64,128,256] {
    try draw(p,root.appendingPathComponent("win-\(p).png"),margin:0.005)
}
