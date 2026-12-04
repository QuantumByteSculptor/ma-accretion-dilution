import CoreGraphics
import Foundation
import ImageIO
import UniformTypeIdentifiers

let destination = URL(fileURLWithPath: CommandLine.arguments[1])
let colorSpace = CGColorSpace(name: CGColorSpace.sRGB)!

func color(_ red: CGFloat, _ green: CGFloat, _ blue: CGFloat) -> CGColor {
    CGColor(srgbRed: red, green: green, blue: blue, alpha: 1)
}

func drawIcon(size: Int) -> CGImage {
    let context = CGContext(data: nil, width: size, height: size, bitsPerComponent: 8,
                            bytesPerRow: 0, space: colorSpace,
                            bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)!
    let scale = CGFloat(size) / 1024
    context.scaleBy(x: scale, y: scale)
    let tile = CGPath(roundedRect: CGRect(x: 70, y: 70, width: 884, height: 884),
                      cornerWidth: 198, cornerHeight: 198, transform: nil)
    context.addPath(tile)
    context.setFillColor(color(0.06, 0.06, 0.06))
    context.fillPath()
    context.addPath(tile)
    context.setStrokeColor(color(0.25, 0.24, 0.22))
    context.setLineWidth(18)
    context.strokePath()

    // Two deal paths converge, then continue upward as a single line.
    context.setLineCap(.round)
    context.setLineJoin(.round)
    context.setLineWidth(58)
    context.setStrokeColor(color(0.63, 0.60, 0.54))
    context.move(to: CGPoint(x: 244, y: 548))
    context.addLine(to: CGPoint(x: 385, y: 548))
    context.addLine(to: CGPoint(x: 506, y: 420))
    context.strokePath()

    context.setStrokeColor(color(0.96, 0.95, 0.91))
    context.move(to: CGPoint(x: 244, y: 310))
    context.addLine(to: CGPoint(x: 381, y: 310))
    context.addLine(to: CGPoint(x: 506, y: 420))
    context.addLine(to: CGPoint(x: 753, y: 705))
    context.move(to: CGPoint(x: 604, y: 705))
    context.addLine(to: CGPoint(x: 753, y: 705))
    context.addLine(to: CGPoint(x: 753, y: 556))
    context.strokePath()

    return context.makeImage()!
}

// An ICNS record contains a four-byte identifier and its inclusive length.
func record(_ identifier: String, payload: Data) -> Data {
    var data = Data(identifier.utf8)
    var length = UInt32(payload.count + 8).bigEndian
    withUnsafeBytes(of: &length) { data.append(contentsOf: $0) }
    data.append(payload)
    return data
}

func png(size: Int) -> Data {
    let output = NSMutableData()
    let destination = CGImageDestinationCreateWithData(output, UTType.png.identifier as CFString, 1, nil)!
    CGImageDestinationAddImage(destination, drawIcon(size: size), nil)
    guard CGImageDestinationFinalize(destination) else {
        fatalError("Impossible d’encoder l’icône de \(size) pixels.")
    }
    return output as Data
}

let representations: [(String, Int)] = [
    ("icp4", 16), ("icp5", 32), ("ic07", 128), ("ic08", 256), ("ic09", 512),
    ("ic11", 32), ("ic12", 64), ("ic13", 256), ("ic14", 512), ("ic10", 1024),
]
let images = representations.reduce(into: Data()) { data, representation in
    data.append(record(representation.0, payload: png(size: representation.1)))
}
try record("icns", payload: images).write(to: destination)
