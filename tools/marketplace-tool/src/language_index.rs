use std::collections::BTreeMap;
use std::collections::BTreeSet;

use serde::Serialize;

use crate::model::PackageId;
use crate::model::Submission;
use crate::model::is_false;

pub(crate) const LANGUAGE_INDEX_TARGET: &str = "marketplace/languages/index.json";

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
struct LanguageIndex<'a> {
    schema_version: u32,
    languages: Vec<LanguageIndexEntry<'a>>,
}

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
struct LanguageIndexEntry<'a> {
    id: &'a str,
    display_name: &'a str,
    #[serde(skip_serializing_if = "BTreeSet::is_empty")]
    aliases: BTreeSet<&'a str>,
    #[serde(skip_serializing_if = "BTreeSet::is_empty")]
    file_extensions: BTreeSet<&'a str>,
    packages: BTreeSet<LanguagePackageRef<'a>>,
}

#[derive(Serialize, Eq, Ord, PartialEq, PartialOrd)]
#[serde(rename_all = "camelCase")]
struct LanguagePackageRef<'a> {
    id: &'a PackageId,
    version: String,
    #[serde(skip_serializing_if = "is_false")]
    lsp: bool,
    #[serde(skip_serializing_if = "Option::is_none")]
    language_server: Option<&'a str>,
}

pub(crate) fn language_index_bytes(submissions: &[Submission]) -> Result<Vec<u8>, String> {
    let mut languages = BTreeMap::new();
    for submission in submissions.iter().filter(|s| !s.revoked && !s.unlisted) {
        for language in &submission.manifest.languages {
            let entry =
                languages
                    .entry(language.id.as_str())
                    .or_insert_with(|| LanguageIndexEntry {
                        id: &language.id,
                        display_name: &language.display_name,
                        aliases: BTreeSet::new(),
                        file_extensions: BTreeSet::new(),
                        packages: BTreeSet::new(),
                    });
            if entry.display_name != language.display_name {
                return Err(format!(
                    "language '{}' has conflicting displayName values",
                    language.id
                ));
            }
            entry
                .aliases
                .extend(language.aliases.iter().map(String::as_str));
            entry
                .file_extensions
                .extend(language.file_extensions.iter().map(String::as_str));
            entry.packages.insert(LanguagePackageRef {
                id: &submission.manifest.id,
                version: submission.manifest.version.to_string(),
                lsp: language.has_lsp(),
                language_server: language.language_server.as_deref(),
            });
        }
    }

    let index = LanguageIndex {
        schema_version: 2,
        languages: languages.into_values().collect(),
    };
    let mut bytes = serde_json::to_vec_pretty(&index)
        .map_err(|error| format!("language index cannot be serialized: {error}"))?;
    bytes.push(b'\n');
    Ok(bytes)
}

#[cfg(test)]
#[path = "language_index_tests.rs"]
mod tests;
