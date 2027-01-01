import CoreGraphics
import Darwin
import Foundation
import ImageIO

let canvasSize = 1024
let canvas = CGFloat(canvasSize)
let sRGB = CGColorSpace(name: CGColorSpace.sRGB)!

enum IconError: Error, CustomStringConvertible {
    case contextCreationFailed
    case imageCreationFailed
    case imageDestinationFailed

    var description: String {
        switch self {
        case .contextCreationFailed:
            return "Unable to create a Core Graphics bitmap context."
        case .imageCreationFailed:
            return "Unable to create an image from the bitmap context."
        case .imageDestinationFailed:
            return "Unable to create or finalize a PNG destination."
        }
    }
}

func color(_ hex: UInt32, alpha: CGFloat = 1) -> CGColor {
    let red = CGFloat((hex >> 16) & 0xFF) / 255
    let green = CGFloat((hex >> 8) & 0xFF) / 255
    let blue = CGFloat(hex & 0xFF) / 255
    return CGColor(colorSpace: sRGB, components: [red, green, blue, alpha])!
}

func makeContext(alphaInfo: CGImageAlphaInfo) throws -> CGContext {
    let bitmapInfo = CGBitmapInfo.byteOrder32Big.rawValue | alphaInfo.rawValue
    guard let context = CGContext(
        data: nil,
        width: canvasSize,
        height: canvasSize,
        bitsPerComponent: 8,
        bytesPerRow: canvasSize * 4,
        space: sRGB,
        bitmapInfo: bitmapInfo
    ) else {
        throw IconError.contextCreationFailed
    }

    context.interpolationQuality = .high
    context.setAllowsAntialiasing(true)
    context.setShouldAntialias(true)
    context.setBlendMode(.normal)
    return context
}

func drawLinearGradient(
    _ context: CGContext,
    colors: [CGColor],
    locations: [CGFloat],
    from start: CGPoint,
    to end: CGPoint
) {
    guard let gradient = CGGradient(
        colorsSpace: sRGB,
        colors: colors as CFArray,
        locations: locations
    ) else {
        return
    }

    context.drawLinearGradient(
        gradient,
        start: start,
        end: end,
        options: [.drawsBeforeStartLocation, .drawsAfterEndLocation]
    )
}

func drawRadialGlow(
    _ context: CGContext,
    center: CGPoint,
    radius: CGFloat,
    colors: [CGColor]
) {
    guard let gradient = CGGradient(
        colorsSpace: sRGB,
        colors: colors as CFArray,
        locations: nil
    ) else {
        return
    }

    context.drawRadialGradient(
        gradient,
        startCenter: center,
        startRadius: 0,
        endCenter: center,
        endRadius: radius,
        options: [.drawsAfterEndLocation]
    )
}

func drawBackground(_ context: CGContext) {
    drawLinearGradient(
        context,
        colors: [
            color(0xEBC5FF),
            color(0xC695FF),
            color(0x9A67EC),
            color(0x6037C5)
        ],
        locations: [0.0, 0.30, 0.64, 1.0],
        from: CGPoint(x: 92, y: 0),
        to: CGPoint(x: 932, y: canvas)
    )

    drawRadialGlow(
        context,
        center: CGPoint(x: 780, y: 170),
        radius: 610,
        colors: [
            color(0xB9E3FF, alpha: 0.58),
            color(0xB9E3FF, alpha: 0.22),
            color(0xB9E3FF, alpha: 0.0)
        ]
    )

    drawRadialGlow(
        context,
        center: CGPoint(x: 155, y: 820),
        radius: 540,
        colors: [
            color(0xFF9CDA, alpha: 0.34),
            color(0xFF9CDA, alpha: 0.15),
            color(0xFF9CDA, alpha: 0.0)
        ]
    )

    drawRadialGlow(
        context,
        center: CGPoint(x: 115, y: 55),
        radius: 540,
        colors: [
            color(0xFFF5FF, alpha: 0.34),
            color(0xFFF5FF, alpha: 0.10),
            color(0xFFF5FF, alpha: 0.0)
        ]
    )

    drawLinearGradient(
        context,
        colors: [
            color(0x3B1B88, alpha: 0.0),
            color(0x3B1B88, alpha: 0.25)
        ],
        locations: [0.0, 1.0],
        from: CGPoint(x: 0, y: 530),
        to: CGPoint(x: 0, y: canvas)
    )

    drawRadialGlow(
        context,
        center: CGPoint(x: 512, y: 492),
        radius: 500,
        colors: [
            color(0xF7E8FF, alpha: 0.13),
            color(0xF7E8FF, alpha: 0.045),
            color(0xF7E8FF, alpha: 0.0)
        ]
    )
}

func wavePoint(_ x: CGFloat, _ y: CGFloat) -> CGPoint {
    let scale: CGFloat = 1.18
    let center = CGPoint(x: 512, y: 504)
    return CGPoint(
        x: center.x + (x * 4 - 512) * scale,
        y: center.y + (y * 4 - 512) * scale
    )
}

func makeWaveformPath() -> CGPath {
    let path = CGMutablePath()

    path.move(to: wavePoint(67, 134))
    path.addCurve(
        to: wavePoint(79, 122),
        control1: wavePoint(74, 134),
        control2: wavePoint(79, 129)
    )
    path.addLine(to: wavePoint(79, 97))
    path.addCurve(
        to: wavePoint(91.5, 84.5),
        control1: wavePoint(79, 90.096),
        control2: wavePoint(84.596, 84.5)
    )
    path.addCurve(
        to: wavePoint(104, 97),
        control1: wavePoint(98.404, 84.5),
        control2: wavePoint(104, 90.096)
    )
    path.addLine(to: wavePoint(104, 177))
    path.addCurve(
        to: wavePoint(116, 189),
        control1: wavePoint(104, 183.404),
        control2: wavePoint(109.596, 189)
    )
    path.addCurve(
        to: wavePoint(128, 177),
        control1: wavePoint(122.404, 189),
        control2: wavePoint(128, 183.404)
    )
    path.addLine(to: wavePoint(128, 79))
    path.addCurve(
        to: wavePoint(140.5, 66.5),
        control1: wavePoint(128, 72.096),
        control2: wavePoint(133.596, 66.5)
    )
    path.addCurve(
        to: wavePoint(153, 79),
        control1: wavePoint(147.404, 66.5),
        control2: wavePoint(153, 72.096)
    )
    path.addLine(to: wavePoint(153, 158))
    path.addCurve(
        to: wavePoint(165, 170.5),
        control1: wavePoint(153, 164.904),
        control2: wavePoint(158.596, 170.5)
    )
    path.addCurve(
        to: wavePoint(177, 158),
        control1: wavePoint(171.404, 170.5),
        control2: wavePoint(177, 164.904)
    )
    path.addLine(to: wavePoint(177, 134))
    path.addCurve(
        to: wavePoint(189, 122),
        control1: wavePoint(177, 127),
        control2: wavePoint(182, 122)
    )

    return path
}

func drawWaveform(_ context: CGContext) {
    let path = makeWaveformPath()
    let strokeWidth: CGFloat = 56

    context.saveGState()
    context.setShadow(
        offset: CGSize(width: 0, height: 14),
        blur: 28,
        color: color(0x1A0628, alpha: 0.32)
    )
    context.addPath(path)
    context.setLineWidth(strokeWidth)
    context.setLineCap(.round)
    context.setLineJoin(.round)
    context.setStrokeColor(color(0x230A32))
    context.strokePath()
    context.restoreGState()

    context.saveGState()
    context.addPath(path)
    context.setLineWidth(strokeWidth)
    context.setLineCap(.round)
    context.setLineJoin(.round)
    context.replacePathWithStrokedPath()
    context.clip()

    drawLinearGradient(
        context,
        colors: [
            color(0x351342),
            color(0x260B35),
            color(0x17051F)
        ],
        locations: [0.0, 0.46, 1.0],
        from: CGPoint(x: 0, y: 186),
        to: CGPoint(x: 0, y: 820)
    )

    drawLinearGradient(
        context,
        colors: [
            color(0xFFFFFF, alpha: 0.10),
            color(0xFFFFFF, alpha: 0.0)
        ],
        locations: [0.0, 1.0],
        from: CGPoint(x: 170, y: 186),
        to: CGPoint(x: 660, y: 570)
    )
    context.restoreGState()
}

func drawArtwork(_ context: CGContext) {
    context.saveGState()
    context.clip(to: CGRect(x: 0, y: 0, width: canvas, height: canvas))
    drawBackground(context)
    drawWaveform(context)
    context.restoreGState()
}

func signedPower(_ value: CGFloat, _ exponent: CGFloat) -> CGFloat {
    let magnitude = pow(abs(value), exponent)
    return value < 0 ? -magnitude : magnitude
}

func squircleSample(
    at angle: CGFloat,
    center: CGPoint,
    radii: CGSize,
    exponent: CGFloat
) -> (point: CGPoint, tangent: CGPoint) {
    let cosine = cos(angle)
    let sine = sin(angle)
    let power = 2.0 / exponent
    let point = CGPoint(
        x: center.x + radii.width * signedPower(cosine, power),
        y: center.y + radii.height * signedPower(sine, power)
    )

    let cosineDerivative = abs(cosine) < 1e-9
        ? 0
        : pow(abs(cosine), power - 1) * sine
    let sineDerivative = abs(sine) < 1e-9
        ? 0
        : pow(abs(sine), power - 1) * cosine
    let tangent = CGPoint(
        x: -radii.width * power * cosineDerivative,
        y: radii.height * power * sineDerivative
    )
    return (point, tangent)
}

func makeSquirclePath(in rect: CGRect, exponent: CGFloat, segmentsPerQuadrant: Int = 28) -> CGPath {
    let path = CGMutablePath()
    let center = CGPoint(x: rect.midX, y: rect.midY)
    let radii = CGSize(width: rect.width / 2, height: rect.height / 2)
    let segmentCount = segmentsPerQuadrant * 4
    let step = (2 * CGFloat.pi) / CGFloat(segmentCount)
    let first = squircleSample(at: 0, center: center, radii: radii, exponent: exponent)
    path.move(to: first.point)

    for index in 0..<segmentCount {
        let startAngle = CGFloat(index) * step
        let endAngle = startAngle + step
        let start = squircleSample(at: startAngle, center: center, radii: radii, exponent: exponent)
        let end = squircleSample(at: endAngle, center: center, radii: radii, exponent: exponent)
        let control1 = CGPoint(
            x: start.point.x + start.tangent.x * step / 3,
            y: start.point.y + start.tangent.y * step / 3
        )
        let control2 = CGPoint(
            x: end.point.x - end.tangent.x * step / 3,
            y: end.point.y - end.tangent.y * step / 3
        )
        path.addCurve(to: end.point, control1: control1, control2: control2)
    }

    path.closeSubpath()
    return path
}

func flipToTopLeft(_ context: CGContext) {
    context.translateBy(x: 0, y: canvas)
    context.scaleBy(x: 1, y: -1)
}

func renderSquareIcon() throws -> CGImage {
    let context = try makeContext(alphaInfo: .noneSkipLast)
    context.setFillColor(color(0x9A67EC))
    context.fill(CGRect(x: 0, y: 0, width: canvas, height: canvas))

    context.saveGState()
    flipToTopLeft(context)
    drawArtwork(context)
    context.restoreGState()

    guard let image = context.makeImage() else {
        throw IconError.imageCreationFailed
    }
    return image
}

func renderLegacyIcon() throws -> CGImage {
    let context = try makeContext(alphaInfo: .premultipliedLast)
    context.clear(CGRect(x: 0, y: 0, width: canvas, height: canvas))

    let tileRect = CGRect(x: 100, y: 100, width: 824, height: 824)
    let tilePath = makeSquirclePath(in: tileRect, exponent: 4.8)

    context.saveGState()
    context.setShadow(
        offset: CGSize(width: 0, height: -14),
        blur: 38,
        color: color(0x12051F, alpha: 0.26)
    )
    context.addPath(tilePath)
    context.setFillColor(color(0x7447D2))
    context.fillPath()
    context.restoreGState()

    context.saveGState()
    context.setShadow(
        offset: CGSize(width: 0, height: -4),
        blur: 12,
        color: color(0x12051F, alpha: 0.14)
    )
    context.addPath(tilePath)
    context.setFillColor(color(0x7447D2))
    context.fillPath()
    context.restoreGState()

    context.saveGState()
    context.addPath(tilePath)
    context.clip()
    flipToTopLeft(context)
    context.translateBy(x: tileRect.minX, y: tileRect.minY)
    let artworkScale = tileRect.width / canvas
    context.scaleBy(x: artworkScale, y: artworkScale)
    drawArtwork(context)
    context.restoreGState()

    context.saveGState()
    context.addPath(tilePath)
    context.clip()
    flipToTopLeft(context)
    let rimPath = makeSquirclePath(in: tileRect, exponent: 4.8)
    let strokedRim = rimPath.copy(
        strokingWithWidth: 3,
        lineCap: .round,
        lineJoin: .round,
        miterLimit: 10
    )
    context.addPath(strokedRim)
    context.clip()
    drawLinearGradient(
        context,
        colors: [
            color(0xFFFFFF, alpha: 0.62),
            color(0xFFFFFF, alpha: 0.12),
            color(0xFFFFFF, alpha: 0.0),
            color(0x14061F, alpha: 0.22)
        ],
        locations: [0.0, 0.30, 0.66, 1.0],
        from: CGPoint(x: 0, y: tileRect.minY),
        to: CGPoint(x: 0, y: tileRect.maxY)
    )
    context.restoreGState()

    guard let image = context.makeImage() else {
        throw IconError.imageCreationFailed
    }
    return image
}

func writePNG(_ image: CGImage, to url: URL) throws {
    let pngData = NSMutableData()
    guard let destination = CGImageDestinationCreateWithData(
        pngData as CFMutableData,
        "public.png" as CFString,
        1,
        nil
    ) else {
        throw IconError.imageDestinationFailed
    }

    let properties: CFDictionary = [
        kCGImagePropertyPNGDictionary: [
            kCGImagePropertyPNGInterlaceType: 0
        ]
    ] as CFDictionary
    CGImageDestinationAddImage(destination, image, properties)

    guard CGImageDestinationFinalize(destination) else {
        throw IconError.imageDestinationFailed
    }
    try (pngData as Data).write(to: url, options: .atomic)
}

do {
    let currentDirectory = URL(fileURLWithPath: FileManager.default.currentDirectoryPath, isDirectory: true)
    let scriptURL = URL(fileURLWithPath: #filePath, relativeTo: currentDirectory).standardizedFileURL
    let outputDirectory = scriptURL.deletingLastPathComponent()
    try FileManager.default.createDirectory(at: outputDirectory, withIntermediateDirectories: true)

    let squareImage = try renderSquareIcon()
    let legacyImage = try renderLegacyIcon()
    try writePNG(squareImage, to: outputDirectory.appendingPathComponent("icon.png"))
    try writePNG(legacyImage, to: outputDirectory.appendingPathComponent("legacy.png"))
    print("Rendered icon.png and legacy.png at \(outputDirectory.path)")
} catch {
    FileHandle.standardError.write(Data("Icon generation failed: \(error)\n".utf8))
    exit(1)
}
