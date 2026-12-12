use crate::model::PackageManifest;
use crate::model::PackagePath;
use crate::model::PackageType;
use crate::model::PackageVersion;
use crate::model::valid_identifier_segment;

pub(crate) const REVOCATIONS_TARGET: &str = "marketplace/revocations.json";
pub(crate) const REVOCATIONS_SOURCE: &str = "revocations/revocations.json";

/// A release has two repository paths but only one history and revocation check.
/// Forward slashes are required by Git on every platform.
#[derive(Debug, Eq, Ord, PartialEq, PartialOrd)]
pub(crate) struct ReleasePaths {
    pub(crate) source: String,
    pub(crate) catalog: String,
}

impl ReleasePaths {
    pub(crate) fn new(kind: PackageType, name: &str, version: &PackageVersion) -> Self {
        let family = kind.family_directory();
        Self {
            source: format!("src/{family}/{name}/{version}"),
            catalog: format!("catalog/{family}/{name}/{version}.json"),
        }
    }

    pub(crate) fn from_selector(selector: &str) -> Result<Self, String> {
        // The catalog grammar requires exactly three components and no payload suffix.
        Self::from_git_path(&format!("catalog/{selector}.json"))?
            .ok_or_else(|| format!("invalid release selector '{selector}'"))
    }

    pub(crate) fn from_git_path(path: &str) -> Result<Option<Self>, String> {
        let mut parts = path.split('/');
        let root = parts.next().unwrap_or_default();
        if !matches!(root, "src" | "catalog") {
            return Ok(None);
        }
        let invalid = || format!("invalid package release path '{path}'");
        let Some(kind) = parts.next().and_then(PackageType::from_family_directory) else {
            return if root == "src" {
                Ok(None)
            } else {
                Err(invalid())
            };
        };
        let name = parts.next().ok_or_else(invalid)?;
        let version = parts.next();
        if root == "src" && name == "README.md" && version.is_none() {
            return Ok(None);
        }
        if !valid_identifier_segment(name) {
            return Err(invalid());
        }
        let version = version.ok_or_else(invalid)?;
        let version = if root == "catalog" {
            if parts.next().is_some() {
                return Err(invalid());
            }
            version.strip_suffix(".json").ok_or_else(invalid)?
        } else {
            version
        };
        Ok(Some(Self::new(kind, name, &PackageVersion::new(version)?)))
    }
}

impl PackageManifest {
    pub(crate) fn package_target(&self) -> String {
        format!("packages/{}/{}.zip", self.id, self.version)
    }

    pub(crate) fn icon_target(&self) -> Option<(&PackagePath, String)> {
        self.icon.as_ref().map(|icon| {
            (
                icon,
                format!("packages/{}/{}/icon.svg", self.id, self.version),
            )
        })
    }
}
