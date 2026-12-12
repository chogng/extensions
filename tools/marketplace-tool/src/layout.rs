use std::path::Path;
use std::path::PathBuf;

use tough::TargetName;

use crate::model::PackageId;
use crate::model::PackageType;
use crate::model::PackageVersion;

pub(crate) const REVOCATIONS_TARGET: &str = "marketplace/revocations.json";
pub(crate) const REVOCATIONS_SOURCE: &str = "revocations/revocations.json";

pub(crate) struct RepositoryLayout;

impl RepositoryLayout {
    pub(crate) fn source_root(repository_root: &Path, package_type: PackageType) -> PathBuf {
        repository_root
            .join("src")
            .join(package_type.family_directory())
    }

    pub(crate) fn catalog_path(
        repository_root: &Path,
        package_type: PackageType,
        package_name: &str,
        version: &PackageVersion,
    ) -> PathBuf {
        repository_root.join(Self::catalog_relative(package_type, package_name, version))
    }

    pub(crate) fn catalog_relative(
        package_type: PackageType,
        package_name: &str,
        version: &PackageVersion,
    ) -> String {
        format!(
            "catalog/{}/{}/{}.json",
            package_type.family_directory(),
            package_name,
            version
        )
    }

    pub(crate) fn icon_target(package_id: &PackageId, version: &PackageVersion) -> String {
        format!("packages/{package_id}/{version}/icon.svg")
    }

    pub(crate) fn package_target(
        package_id: &PackageId,
        version: &PackageVersion,
    ) -> Result<TargetName, String> {
        TargetName::new(format!("packages/{package_id}/{version}.zip"))
            .map_err(|error| format!("package target name is invalid: {error}"))
    }
}
