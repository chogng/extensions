//! Translate only signed display metadata, after snapshotting the immutable package.
use std::collections::BTreeMap;
use std::path::Path;

use crate::model::{Description, PackageType, Submission};
use crate::validate::{ValidatedRepository, read_regular, validate_repository};

type CopyMap = BTreeMap<String, String>;
type Fields = BTreeMap<String, CopyMap>;
pub(crate) type Catalog = BTreeMap<String, Fields>;

fn key(item: &Submission) -> String {
    format!("{}@{}", item.manifest.id, item.manifest.version)
}

fn fields(item: &Submission) -> Fields {
    let mut result = Fields::new();
    if item.manifest.package_type != PackageType::Plugin || item.revoked {
        return result;
    }
    if let (Description::Localized(summary), Some(description)) =
        (&item.manifest.description, &item.manifest.overview)
    {
        result.insert("summary".into(), summary.clone());
        result.insert("description".into(), description.clone());
    }
    for (id, preview) in &item.snapshot.mcp_previews {
        for (name, copy) in [
            ("label", &preview.label),
            ("description", &preview.description),
        ] {
            if !copy.is_empty() {
                result.insert(format!("servers/{id}/{name}"), copy.clone());
            }
        }
    }
    result
}

pub(crate) fn extract(items: &[Submission]) -> Catalog {
    items
        .iter()
        .filter_map(|item| {
            let copy = fields(item);
            (!copy.is_empty()).then(|| (key(item), copy))
        })
        .collect()
}

pub(crate) fn apply(items: &mut [Submission], catalog: &Catalog) -> Result<(), String> {
    for item in items {
        let original = fields(item);
        if original.is_empty() {
            continue;
        }
        let id = key(item);
        let translated = catalog
            .get(&id)
            .ok_or_else(|| format!("missing translations for {id}"))?;
        if !original.keys().eq(translated.keys())
            || original
                .iter()
                .any(|(k, v)| v.get("en") != translated[k].get("en"))
        {
            return Err(format!("translation source mismatch for {id}"));
        }
        if let Some(summary) = translated.get("summary") {
            item.manifest.description = Description::Localized(summary.clone());
            item.manifest.overview = Some(translated["description"].clone());
            item.manifest.validate()?;
        }
        for (server, preview) in &mut item.snapshot.mcp_previews {
            for (name, copy) in [
                ("label", &mut preview.label),
                ("description", &mut preview.description),
            ] {
                if !copy.is_empty() {
                    copy.clone_from(&translated[&format!("servers/{server}/{name}")]);
                }
            }
            preview.validate()?;
        }
    }
    Ok(())
}

pub(crate) fn localized_repository(root: &Path) -> Result<ValidatedRepository, String> {
    let mut source = validate_repository(root)?;
    if let Some(path) = std::env::var_os("MARKETPLACE_TRANSLATIONS") {
        let bytes = read_regular(Path::new(&path), 64 * 1024 * 1024)?;
        let catalog = serde_json::from_slice(&bytes)
            .map_err(|e| format!("invalid translation catalog: {e}"))?;
        apply(&mut source.submissions, &catalog)?;
    }
    Ok(source)
}
