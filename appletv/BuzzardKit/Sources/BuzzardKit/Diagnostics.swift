import Foundation

// GET /api/diag, /api/diag/storage and the ring calibration (software/buzzard/diag.py).

public struct Diagnostics: Decodable, Equatable, Sendable {
    public struct Buttons: Decodable, Equatable, Sendable {
        public struct Level: Decodable, Equatable, Sendable { public var gpio: Int?; public var pressed: Bool? }
        public var error: String?
        public var chip: String?
        public var edges: Int?
        public var buttons: [String: Level]?
    }

    public struct Ring: Decodable, Equatable, Sendable {
        public var driver: String?
        public var error: String?
        public var brightness: Double?
        public var testPattern: String?
        public var pixels: [String]?
        enum CodingKeys: String, CodingKey { case driver, error, brightness, pixels, testPattern = "test_pattern" }
    }

    public struct Press: Decodable, Equatable, Sendable {
        public var button: String
        public var phase: String?
        public var result: String?
        public var source: String?
        public var lagMs: Double?
        public var agoS: Double
        enum CodingKeys: String, CodingKey { case button, phase, result, source, lagMs = "lag_ms", agoS = "ago_s" }
    }

    public struct Cards: Decodable, Equatable, Sendable {
        public struct Reader: Decodable, Equatable, Sendable {
            public var driver: String?
            public var connected: Bool?
            public var error: String?
            public var firmware: String?
            public var port: String?
            public var card: String?
        }
        public struct Card: Decodable, Equatable, Sendable, Identifiable { public var id: String; public var name: String }
        public struct Tap: Decodable, Equatable, Sendable {
            public var card: String
            public var result: String?
            public var ts: Double?
            public var agoS: Double
            enum CodingKeys: String, CodingKey { case card, result, ts, agoS = "ago_s" }
        }
        public var reader: Reader
        public var cards: [Card]
        public var taps: [Tap]

        public func name(_ id: String) -> String? { cards.first { $0.id == id }?.name }

        public var note: String {
            switch reader.driver {
            case nil, "none": return "No card reader set up (it's optional)."
            case "simulator": return "Simulator: no reader; tap a test card instead."
            default:
                guard reader.connected == true else { return "Looking for a reader on \(reader.port ?? "?")…" }
                return "Reader ready (\(reader.firmware ?? "?") on \(reader.port ?? "?")). "
                    + (reader.card.map { "Card on it now: \($0)" } ?? "Hold a card on it.")
            }
        }
    }

    public struct System: Decodable, Equatable, Sendable {
        public struct Throttled: Decodable, Equatable, Sendable { public var ok: Bool; public var flags: [String]? }
        public struct Version: Decodable, Equatable, Sendable { public var commit: String? }
        public var hostname: String?
        public var addresses: [String]?
        public var cpuTempC: Double?
        public var throttled: Throttled?
        public var systemUptimeS: Double?
        public var appUptimeS: Double?
        public var version: Version?
        enum CodingKeys: String, CodingKey {
            case hostname, addresses, throttled, version
            case cpuTempC = "cpu_temp_c", systemUptimeS = "system_uptime_s", appUptimeS = "app_uptime_s"
        }
    }

    public struct HTTPS: Decodable, Equatable, Sendable {
        public struct DNS: Decodable, Equatable, Sendable { public var ok: Bool?; public var ip: String?; public var error: String? }
        public var fqdn: String
        public var certExpires: String?
        public var daysLeft: Int?
        public var dns: DNS?
        enum CodingKeys: String, CodingKey { case fqdn, dns, certExpires = "cert_expires", daysLeft = "days_left" }
    }

    public struct VoiceService: Decodable, Equatable, Sendable {
        public var up: Bool?
        public var voiceName: String?
        public var error: String?
        public var queue: Int?
        public var making: String?
        public var made: Int?
        enum CodingKeys: String, CodingKey { case up, error, queue, making, made, voiceName = "voice_name" }
    }

    public var mode: String
    public var phase: String
    public var buttons: Buttons?
    public var ring: Ring?
    public var presses: [Press]
    public var nfc: Cards?
    public var system: System?
    public var https: HTTPS?
    public var cloud: CloudStatus?
    public var voice: VoiceService?

    public var simulator: Bool { mode == "simulator" }

    enum CodingKeys: String, CodingKey { case mode, phase, buttons, ring, presses, nfc, system, https, cloud, voice }

    public init(from d: Decoder) throws {
        let c = try d.container(keyedBy: CodingKeys.self)
        mode = (try? c.decode(String.self, forKey: .mode)) ?? ""
        phase = (try? c.decode(String.self, forKey: .phase)) ?? ""
        buttons = try? c.decode(Buttons.self, forKey: .buttons)
        ring = try? c.decode(Ring.self, forKey: .ring)
        presses = (try? c.decode([Press].self, forKey: .presses)) ?? []
        nfc = try? c.decode(Cards.self, forKey: .nfc)
        system = try? c.decode(System.self, forKey: .system)
        https = try? c.decode(HTTPS.self, forKey: .https)
        cloud = try? c.decode(CloudStatus.self, forKey: .cloud)
        voice = try? c.decode(VoiceService.self, forKey: .voice)
    }

    /// Held down now (hardware), or pressed in the last moment (everywhere).
    public func isLit(_ button: String) -> Bool {
        buttons?.buttons?[button]?.pressed == true || presses.contains { $0.button == button && $0.agoS < 0.6 }
    }

    /// The System list: a name, what it says, and whether that's a problem.
    public struct Fact: Equatable, Sendable, Identifiable {
        public var id: String
        public var text: String
        public var warn = false
    }

    public var facts: [Fact] {
        let s = system
        var f = [
            Fact(id: "Hostname", text: s?.hostname ?? "–"),
            Fact(id: "Addresses", text: s?.addresses.map { $0.joined(separator: ", ") } ?? "–"),
            Fact(id: "CPU temperature", text: s?.cpuTempC.map { "\($0) °C" } ?? "–"),
        ]
        if let t = s?.throttled {
            f.append(Fact(id: "Power", text: t.ok ? "OK" : (t.flags ?? []).joined(separator: ", "), warn: !t.ok))
        } else { f.append(Fact(id: "Power", text: "–")) }
        f.append(Fact(id: "Up", text: "system \(Self.duration(s?.systemUptimeS)), app \(Self.duration(s?.appUptimeS))"))
        f.append(Fact(id: "Version", text: s?.version?.commit ?? "–"))
        if let h = https {
            f.append(h.certExpires == nil ? Fact(id: "HTTPS", text: "\(h.fqdn): no certificate yet", warn: true)
                : Fact(id: "HTTPS", text: "\(h.fqdn), certificate \(h.daysLeft ?? 0) days left", warn: (h.daysLeft ?? 0) < 14))
            if let dns = h.dns {
                f.append(dns.ok == true ? Fact(id: "DNS record", text: dns.ip ?? "OK")
                    : Fact(id: "DNS record", text: dns.error ?? "failed", warn: true))
            }
        } else { f.append(Fact(id: "HTTPS", text: "not set up")) }
        if let c = cloud, c.configured {
            f.append(c.connected ? Fact(id: "Cloud AI", text: "connected as \(c.hubID ?? "?") · \(c.calls) calls since start")
                : Fact(id: "Cloud AI", text: "offline: \(c.error ?? "connecting…")", warn: true))
        } else { f.append(Fact(id: "Cloud AI", text: "not set up")) }
        if let v = voice {
            f.append(v.up == true ? Fact(id: "Voice", text: "\(v.voiceName ?? "?") · queue \(v.queue ?? 0) · \(v.made ?? 0) made since start")
                : Fact(id: "Voice", text: "not running: \(v.error ?? "starting…")", warn: true))
        } else { f.append(Fact(id: "Voice", text: "turned off")) }
        return f
    }

    public static func duration(_ s: Double?) -> String {
        guard let s else { return "–" }
        return s < 3600 ? "\(Int((s / 60).rounded())) min" : String(format: "%.1f h", s / 3600)
    }

    public static func ago(_ s: Double) -> String {
        s < 60 ? String(format: "%.1f s", s) : "\(Int((s / 60).rounded())) min"
    }
}

/// The LED ring's color calibration.
public struct RingCalibration: Decodable, Equatable, Sendable {
    public var colors: [String: String]
    public var gamma: Double
    public var balance: [Double]
}

/// What fills the hub's microSD card, in bytes.
public struct StorageUse: Decodable, Equatable, Sendable {
    public struct Library: Decodable, Equatable, Sendable { public var bytes: Int; public var library: Int; public var backups: Int }
    public struct VoiceData: Decodable, Equatable, Sendable { public var bytes: Int; public var audio: Int; public var voices: Int; public var unused: Int }
    public struct SystemData: Decodable, Equatable, Sendable { public var bytes: Int }
    public struct GameAudio: Decodable, Equatable, Sendable, Identifiable {
        public var id: String
        public var title: String
        public var bytes: Int
        public var archived: Bool
        public var cleared: Bool
        public var inPlay: Bool
        public var lastPlayed: Double?
        enum CodingKeys: String, CodingKey { case id, title, bytes, archived, cleared, inPlay = "in_play", lastPlayed = "last_played" }
    }

    public var total: Int
    public var used: Int
    public var free: Int
    public var game: Library
    public var voice: VoiceData
    public var system: SystemData
    public var readAloudAvailable: Bool
    public var games: [GameAudio]

    enum CodingKeys: String, CodingKey { case total, used, free, game, voice, system, games, readAloudAvailable = "read_aloud_available" }

    /// "1.2 GB", "63.0 MB", "12 KB": decimal, like the web page and card makers.
    public static func size(_ b: Int) -> String {
        if b >= 1_000_000_000 { return String(format: "%.1f GB", Double(b) / 1e9) }
        if b >= 1_000_000 { return String(format: "%.1f MB", Double(b) / 1e6) }
        return "\(Int((Double(b) / 1e3).rounded())) KB"
    }
}
