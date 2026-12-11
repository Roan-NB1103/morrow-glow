//! UUIDs and registry IDs.

use crate::ResourceKind;
use std::fmt;
use std::str::FromStr;

/// A 128-bit UUID (RFC 9562). Text form: 36 characters, lowercase hex with
/// hyphens after the 8th, 12th, 16th and 20th digit.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash, PartialOrd, Ord)]
pub struct Uuid([u8; 16]);

/// Why a UUID or a [`ResourceId`] was refused.
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum UuidError {
    /// Not 32 hex digits in the 8-4-4-4-12 layout.
    Malformed,
    /// Upper-case hex digits where the canonical (lowercase) form is required.
    NotCanonical,
    /// Not the RFC 9562 variant (`10xx` in the variant bits).
    Variant,
    /// A registry ID must be a version 7 UUID (PostgreSQL `uuidv7()`); this is
    /// the version found.
    Version(u8),
    /// The registry ID has no `<prefix>_` or an unknown prefix.
    Prefix,
}

impl fmt::Display for UuidError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::Malformed => f.write_str("not a UUID (32 hex digits as 8-4-4-4-12)"),
            Self::NotCanonical => f.write_str("UUID is not in lowercase canonical form"),
            Self::Variant => f.write_str("UUID is not of the RFC 9562 variant"),
            Self::Version(v) => write!(f, "registry IDs are version 7 UUIDs, found version {v}"),
            Self::Prefix => f.write_str("registry ID needs a known kind prefix followed by '_'"),
        }
    }
}

impl std::error::Error for UuidError {}

impl Uuid {
    /// The UUID with these 16 bytes (network byte order).
    pub const fn from_bytes(bytes: [u8; 16]) -> Self {
        Self(bytes)
    }

    /// The 16 bytes (network byte order).
    pub const fn as_bytes(&self) -> &[u8; 16] {
        &self.0
    }

    /// Version field (bits 48–51).
    pub const fn version(&self) -> u8 {
        self.0[6] >> 4
    }

    /// True for the RFC 9562 variant (bits 64–65 are `10`).
    pub const fn is_rfc_variant(&self) -> bool {
        self.0[8] & 0xC0 == 0x80
    }

    /// Parses the hyphenated form; hex digits may be upper or lower case, as
    /// sources such as Iceberg metadata do not promise a case.
    pub fn parse(text: &str) -> Result<Self, UuidError> {
        let b = text.as_bytes();
        if b.len() != 36 {
            return Err(UuidError::Malformed);
        }
        let mut out = [0u8; 16];
        let mut digits = 0usize;
        for (i, &c) in b.iter().enumerate() {
            if matches!(i, 8 | 13 | 18 | 23) {
                if c != b'-' {
                    return Err(UuidError::Malformed);
                }
                continue;
            }
            let v = match c {
                b'0'..=b'9' => c - b'0',
                b'a'..=b'f' => c - b'a' + 10,
                b'A'..=b'F' => c - b'A' + 10,
                _ => return Err(UuidError::Malformed),
            };
            out[digits / 2] |= if digits.is_multiple_of(2) { v << 4 } else { v };
            digits += 1;
        }
        Ok(Self(out))
    }

    /// Parses only the canonical lowercase form, so that one UUID has one
    /// spelling.
    pub fn parse_canonical(text: &str) -> Result<Self, UuidError> {
        let uuid = Self::parse(text)?;
        if text.bytes().any(|c| c.is_ascii_uppercase()) {
            return Err(UuidError::NotCanonical);
        }
        Ok(uuid)
    }
}

impl fmt::Display for Uuid {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        for (i, byte) in self.0.iter().enumerate() {
            if matches!(i, 4 | 6 | 8 | 10) {
                f.write_str("-")?;
            }
            write!(f, "{byte:02x}")?;
        }
        Ok(())
    }
}

/// The registry's ID of one resource: an opaque version 7 UUID minted by the
/// registry, together with the resource's kind.
///
/// Text form: `<kind prefix>_<canonical UUID>`, for example
/// `tbl_01936f4e-8c2a-7b3d-9e4f-0a1b2c3d4e5f`. The prefix lets people and
/// tools see the kind, and lets the API refuse an ID of the wrong kind. The
/// UUID alone is the primary key in the registry; it is unique across kinds.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash, PartialOrd, Ord)]
pub struct ResourceId {
    kind: ResourceKind,
    uuid: Uuid,
}

impl ResourceId {
    /// A registry ID; refuses a UUID that is not version 7 of the RFC 9562
    /// variant, which catches IDs taken from elsewhere (for example an
    /// Iceberg `table-uuid`, which is version 4).
    pub fn new(kind: ResourceKind, uuid: Uuid) -> Result<Self, UuidError> {
        if !uuid.is_rfc_variant() {
            return Err(UuidError::Variant);
        }
        if uuid.version() != 7 {
            return Err(UuidError::Version(uuid.version()));
        }
        Ok(Self { kind, uuid })
    }

    pub const fn kind(&self) -> ResourceKind {
        self.kind
    }

    pub const fn uuid(&self) -> Uuid {
        self.uuid
    }

    /// Parses the text form and checks that the ID is of the expected kind.
    pub fn parse_as(text: &str, kind: ResourceKind) -> Result<Self, UuidError> {
        let id: Self = text.parse()?;
        if id.kind != kind {
            return Err(UuidError::Prefix);
        }
        Ok(id)
    }
}

impl FromStr for ResourceId {
    type Err = UuidError;

    /// Parses `<kind prefix>_<canonical UUID>`; only the canonical spelling is
    /// accepted.
    fn from_str(text: &str) -> Result<Self, Self::Err> {
        let (prefix, uuid) = text.split_once('_').ok_or(UuidError::Prefix)?;
        let kind = ResourceKind::from_prefix(prefix).ok_or(UuidError::Prefix)?;
        Self::new(kind, Uuid::parse_canonical(uuid)?)
    }
}

impl fmt::Display for ResourceId {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "{}_{}", self.kind.prefix(), self.uuid)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    /// Returned by `select uuidv7()` on the Playground's PostgreSQL 18.7
    /// (2026-12-11).
    const V7: &str = "01a26354-44e8-7063-aba6-d4b36bef3b24";
    /// `table-uuid` of the Playground table `demo.events` (Polaris 1.9.1,
    /// 2026-12-11): version 4.
    const V4: &str = "2a986138-bc08-4996-a459-7c231a212055";

    #[test]
    fn uuid_round_trips_and_reports_version_and_variant() {
        let u = Uuid::parse(V7).unwrap();
        assert_eq!(u.to_string(), V7);
        assert_eq!(u.version(), 7);
        assert!(u.is_rfc_variant());
        assert_eq!(Uuid::parse(V4).unwrap().version(), 4);
    }

    #[test]
    fn uuid_parse_accepts_upper_case_but_prints_lower_case() {
        let u = Uuid::parse(&V4.to_uppercase()).unwrap();
        assert_eq!(u.to_string(), V4);
        assert_eq!(
            Uuid::parse_canonical(&V4.to_uppercase()),
            Err(UuidError::NotCanonical)
        );
    }

    #[test]
    fn uuid_parse_refuses_other_layouts() {
        for bad in [
            "",
            "2a986138bc084996a4597c231a212055",
            "{2a986138-bc08-4996-a459-7c231a212055}",
            "2a986138-bc08-4996-a459-7c231a21205",
            "2a986138-bc08-4996-a459-7c231a2120555",
            "2a986138-bc084-996-a459-7c231a212055",
            "2a986138-bc08-4996-a459-7c231a21205g",
            "2a986138+bc08-4996-a459-7c231a212055",
            "２a986138-bc08-4996-a459-7c231a212055",
        ] {
            assert_eq!(Uuid::parse(bad), Err(UuidError::Malformed), "{bad:?}");
        }
    }

    #[test]
    fn resource_id_round_trips() {
        let text = format!("tbl_{V7}");
        let id: ResourceId = text.parse().unwrap();
        assert_eq!(id.kind(), ResourceKind::PhysicalTable);
        assert_eq!(id.uuid().to_string(), V7);
        assert_eq!(id.to_string(), text);
        for kind in ResourceKind::ALL {
            let id = ResourceId::new(kind, Uuid::parse(V7).unwrap()).unwrap();
            assert_eq!(id.to_string().parse::<ResourceId>(), Ok(id));
        }
    }

    #[test]
    fn resource_id_refuses_non_v7_and_non_rfc_uuids() {
        assert_eq!(
            format!("tbl_{V4}").parse::<ResourceId>(),
            Err(UuidError::Version(4))
        );
        // Variant bits 11x (reserved for Microsoft) in an otherwise valid v7.
        let other = "01a26354-44e8-7063-eba6-d4b36bef3b24";
        assert_eq!(
            format!("tbl_{other}").parse::<ResourceId>(),
            Err(UuidError::Variant)
        );
    }

    #[test]
    fn resource_id_refuses_bad_prefixes_and_spellings() {
        for bad in [
            V7.to_string(),
            format!("_{V7}"),
            format!("table_{V7}"),
            format!("TBL_{V7}"),
            format!("tbl-{V7}"),
            format!("tbl__{V7}"),
        ] {
            assert!(bad.parse::<ResourceId>().is_err(), "{bad:?}");
        }
        assert_eq!(
            format!("tbl_{}", V7.to_uppercase()).parse::<ResourceId>(),
            Err(UuidError::NotCanonical)
        );
    }

    #[test]
    fn parse_as_refuses_an_id_of_another_kind() {
        let text = format!("col_{V7}");
        assert_eq!(
            ResourceId::parse_as(&text, ResourceKind::PhysicalTable),
            Err(UuidError::Prefix)
        );
        assert!(ResourceId::parse_as(&text, ResourceKind::Column).is_ok());
    }
}
