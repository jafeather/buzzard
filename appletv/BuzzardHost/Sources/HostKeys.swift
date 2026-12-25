import BuzzardKit
import Foundation
import Security

/// This device's key for each hub it's paired with, in the keychain.
enum HostKeys {
    static func load(for hub: SavedHub) -> String? {
        var q = item(hub)
        q[kSecReturnData] = true
        var out: CFTypeRef?
        guard SecItemCopyMatching(q as CFDictionary, &out) == errSecSuccess, let d = out as? Data else { return nil }
        return String(data: d, encoding: .utf8)
    }

    static func save(_ key: String, for hub: SavedHub) {
        SecItemDelete(item(hub) as CFDictionary)
        var q = item(hub)
        q[kSecValueData] = Data(key.utf8)
        q[kSecAttrAccessible] = kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly
        SecItemAdd(q as CFDictionary, nil)
    }

    /// By the hub's id, so the key still fits when its address changes.
    private static func item(_ hub: SavedHub) -> [CFString: Any] {
        [kSecClass: kSecClassGenericPassword, kSecAttrService: "buzzard-hub", kSecAttrAccount: hub.id ?? hub.url.absoluteString]
    }
}
