// OCR local. Los campos impresos y el texto se leen en regiones diferentes.
import Foundation
import Vision
import ImageIO
import CoreGraphics

struct TextLine: Codable {
    let region: String
    let text: String
    let confidence: Float
}

struct PageResult: Codable {
    let file: String
    let lines: [TextLine]
}

func recognize(_ image: CGImage, region: CGRect, label: String, identifier: Bool = false,
               correction: Bool = false) throws -> [TextLine] {
    let request = VNRecognizeTextRequest()
    request.recognitionLevel = .accurate
    request.usesLanguageCorrection = correction
    let supported: [String]
    do {
        supported = try request.supportedRecognitionLanguages()
    } catch {
        FileHandle.standardError.write(Data("No se pudo consultar idiomas: \(error)\n".utf8))
        throw error
    }
    guard !supported.isEmpty else { throw NSError(domain: "VisionProbe", code: 1) }
    // Set codes and numbers use Latin identifiers even when the title is in
    // another language. A dedicated pass prevents language correction or
    // Japanese OCR from changing a tiny "OBF EN" or "30CEN".
    let preferred = identifier ? ["en-US"] : ["en-US", "es-ES", "ja-JP"]
    let languages = preferred.filter { supported.contains($0) }
    guard !languages.isEmpty else { throw NSError(domain: "VisionProbe", code: 2) }
    request.recognitionLanguages = languages
    request.regionOfInterest = region
    let handler = VNImageRequestHandler(cgImage: image, orientation: .up, options: [:])
    do {
        try handler.perform([request])
    } catch {
        let detail = error as NSError
        FileHandle.standardError.write(Data("Vision perform (\(label)): \(detail.domain) \(detail.code) \(detail.localizedDescription)\n".utf8))
        throw error
    }
    return (request.results ?? []).compactMap { observation in
        guard let top = observation.topCandidates(1).first else { return nil }
        return TextLine(region: label, text: top.string, confidence: top.confidence)
    }
}

func enlargedCrop(_ image: CGImage, left: CGFloat, right: CGFloat) -> CGImage? {
    // Both modern identifiers and vintage collector numbers are printed in
    // a narrow band. Crop real pixels first, rather than upscaling the entire
    // card or modifying the stored scan.
    let width = CGFloat(image.width)
    let height = CGFloat(image.height)
    let rect = CGRect(x: width * left, y: height * 0.865,
                      width: width * (right - left), height: height * 0.135).integral
    guard let crop = image.cropping(to: rect) else { return nil }
    let scale = min(3.0, max(1.0, 1200.0 / Double(crop.width)))
    guard let context = CGContext(data: nil, width: Int(Double(crop.width) * scale),
                                  height: Int(Double(crop.height) * scale), bitsPerComponent: 8,
                                  bytesPerRow: 0, space: CGColorSpaceCreateDeviceRGB(),
                                  bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue) else { return crop }
    context.interpolationQuality = .high
    context.draw(crop, in: CGRect(x: 0, y: 0, width: context.width, height: context.height))
    return context.makeImage() ?? crop
}

let whole = CGRect(x: 0, y: 0, width: 1, height: 1)

do {
    var results = [PageResult]()
    for path in CommandLine.arguments.dropFirst() {
        let url = URL(fileURLWithPath: path)
        let lines = try autoreleasepool {
            guard let source = CGImageSourceCreateWithURL(url as CFURL, nil),
                  let image = CGImageSourceCreateImageAtIndex(source, 0, nil) else {
                throw NSError(domain: "VisionProbe", code: 3)
            }
            var observed = try recognize(image, region: CGRect(x: 0, y: 0.80, width: 1, height: 0.20), label: "header")
                + recognize(image, region: CGRect(x: 0, y: 0, width: 1, height: 0.20), label: "footer")
            if let left = enlargedCrop(image, left: 0, right: 0.52) {
                let detail = (try? recognize(left, region: whole, label: "footer_detail", identifier: true)) ?? []
                observed += detail
                // Older cards may have the collector number in the lower
                // right. Read that half only if the left pass didn't find a
                // ratio or a modern standalone number.
                let text = detail.map(\.text).joined(separator: " ")
                let hasRatio = text.range(of: #"[0-9]+\s*/\s*[0-9]+"#, options: .regularExpression) != nil
                let hasStandalone = text.range(of: #"(SVE|MEE|SVP|MEP)\s*(EN|ES)\s*[0-9]+"#, options: .regularExpression) != nil
                if !hasRatio && !hasStandalone, let right = enlargedCrop(image, left: 0.48, right: 1) {
                    observed += (try? recognize(right, region: whole, label: "footer_detail", identifier: true)) ?? []
                }
            }
            // Actual attacks/rules provide language evidence if the footer
            // marker is unreadable. Correction is allowed only for prose.
            observed += (try? recognize(image, region: CGRect(x: 0.025, y: 0.15, width: 0.95, height: 0.47),
                                       label: "body", correction: true)) ?? []
            return observed
        }
        results.append(PageResult(file: url.lastPathComponent, lines: lines))
    }
    let encoder = JSONEncoder()
    encoder.outputFormatting = [.prettyPrinted, .sortedKeys]
    let encoded = try encoder.encode(results)
    FileHandle.standardOutput.write(encoded)
    FileHandle.standardOutput.write(Data("\n".utf8))
} catch {
    FileHandle.standardError.write(Data("Error OCR local: \(error)\n".utf8))
    exit(1)
}
