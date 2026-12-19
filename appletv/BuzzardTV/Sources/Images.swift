import BuzzardKit
import CoreImage.CIFilterBuiltins
import SwiftUI

extension EnvironmentValues {
    /// The hub this app is showing, for its relative image paths ("/avatars/…").
    @Entry var hubBase: URL?
}

/// A player's picture from the hub in a ring of their color, or a dot of their color.
struct Avatar: View {
    let path: String?
    let color: String
    let size: CGFloat
    var border: CGFloat = 5
    var borderColor: Color?
    @Environment(\.hubBase) private var base

    var body: some View {
        let ring = borderColor ?? Color(hex: color)
        ZStack {
            Circle().fill(Color.ink)
            if let path, let url = URL(string: path, relativeTo: base)?.absoluteURL {
                AsyncImage(url: url) { img in
                    img.resizable().scaledToFill()
                } placeholder: {
                    dot
                }
            } else {
                dot
            }
        }
        .frame(width: size, height: size)
        .clipShape(Circle())
        .overlay(Circle().strokeBorder(ring, lineWidth: border))
    }

    private var dot: some View { Circle().fill(Color(hex: color)).padding(size * 0.22) }
}

/// A QR code made on the device (no request to the hub), sharp at any size.
struct QRCode: View {
    let text: String

    var body: some View {
        if let image = Self.make(text) {
            Image(uiImage: image).interpolation(.none).resizable().scaledToFit()
                .padding(10).background(Color.white, in: RoundedRectangle(cornerRadius: 10))
        } else {
            Color.white
        }
    }

    static func make(_ text: String) -> UIImage? {
        let f = CIFilter.qrCodeGenerator()
        f.message = Data(text.utf8)
        f.correctionLevel = "M"
        guard let out = f.outputImage,
              let cg = CIContext().createCGImage(out, from: out.extent) else { return nil }
        return UIImage(cgImage: cg)
    }
}
