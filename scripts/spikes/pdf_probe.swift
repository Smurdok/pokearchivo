// Prueba diagnóstica de CoreGraphics; no es el adaptador definitivo.
import Foundation
import CoreGraphics
import ImageIO
import UniformTypeIdentifiers

enum ProbeError: Error {
    case usage, invalidPDF, locked, invalidPage, invalidOutput, encoding
}

func run() throws {
    let args = CommandLine.arguments
    guard args.count == 2 || args.count == 4 else { throw ProbeError.usage }
    let source = URL(fileURLWithPath: args[1])
    guard let pdf = CGPDFDocument(source as CFURL) else { throw ProbeError.invalidPDF }
    guard pdf.isUnlocked else { throw ProbeError.locked }
    guard pdf.numberOfPages > 0 else { throw ProbeError.invalidPDF }
    print("Páginas: \(pdf.numberOfPages)")
    for index in 1...pdf.numberOfPages {
        guard let page = pdf.page(at: index) else { throw ProbeError.invalidPage }
        let rect = page.getBoxRect(.cropBox)
        print("\(index): \(rect.width) x \(rect.height) pt, rotación \(page.rotationAngle)")
    }
    guard args.count == 4 else { return }
    let folder = URL(fileURLWithPath: args[2], isDirectory: true)
    guard let dpi = Double(args[3]), (72...300).contains(dpi) else { throw ProbeError.usage }
    for index in 1...pdf.numberOfPages {
        try autoreleasepool {
            guard let page = pdf.page(at: index) else { throw ProbeError.invalidPage }
            let rect = page.getBoxRect(.cropBox)
            let rotated = abs(page.rotationAngle) % 180 == 90
            let width = Int(ceil((rotated ? rect.height : rect.width) * dpi / 72))
            let height = Int(ceil((rotated ? rect.width : rect.height) * dpi / 72))
            guard width > 0, height > 0, width <= 10000, height <= 10000,
                  width * height <= 35_000_000,
                  let context = CGContext(data: nil, width: width, height: height,
                    bitsPerComponent: 8, bytesPerRow: 0,
                    space: CGColorSpaceCreateDeviceRGB(),
                    bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue)
            else { throw ProbeError.invalidPage }
            let target = CGRect(x: 0, y: 0, width: width, height: height)
            context.setFillColor(CGColor(gray: 1, alpha: 1))
            context.fill(target)
            // Escalar explícitamente puntos PDF a píxeles. El transformador
            // por sí solo ajusta/centra la página sin garantizar ampliación.
            let scale = dpi / 72
            context.scaleBy(x: scale, y: scale)
            let pageTarget = CGRect(x: 0, y: 0, width: Double(width) / scale,
                                    height: Double(height) / scale)
            context.concatenate(page.getDrawingTransform(.cropBox, rect: pageTarget,
                                                          rotate: 0, preserveAspectRatio: true))
            context.drawPDFPage(page)
            guard let image = context.makeImage() else { throw ProbeError.encoding }
            let destination = folder.appendingPathComponent(String(format: "page-%04d.png", index))
            guard !FileManager.default.fileExists(atPath: destination.path),
                  let writer = CGImageDestinationCreateWithURL(destination as CFURL,
                    UTType.png.identifier as CFString, 1, nil)
            else { throw ProbeError.invalidOutput }
            CGImageDestinationAddImage(writer, image, nil)
            guard CGImageDestinationFinalize(writer) else { throw ProbeError.encoding }
        }
    }
}

do {
    try run()
} catch {
    FileHandle.standardError.write(Data("Error de prueba PDF: \(error)\n".utf8))
    exit(1)
}
