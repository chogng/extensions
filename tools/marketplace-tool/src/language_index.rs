use std::collections::BTreeMap;
use std::collections::BTreeSet;

use serde::Serialize;

use crate::model::Submission;

pub(crate) const LANGUAGE_INDEX_TARGET: &str = "marketplace/languages/index.json";

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
struct LanguageIndex {
    schema_version: u32,
    languages: Vec<LanguageIndexEntry>,
}

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
struct LanguageIndexEntry {
    id: String,
    display_name: String,
    #[serde(skip_serializing_if = "Vec::is_empty")]
    aliases: Vec<String>,
    #[serde(skip_serializing_if = "Vec::is_empty")]
    file_extensions: Vec<String>,
    packages: Vec<LanguagePackageRef>,
}

#[derive(Serialize, Eq, Ord, PartialEq, PartialOrd)]
#[serde(rename_all = "camelCase")]
struct LanguagePackageRef {
    id: String,
    version: String,
    #[serde(skip_serializing_if = "is_false")]
    lsp: bool,
    #[serde(skip_serializing_if = "Option::is_none")]
    language_server: Option<String>,
}

struct AggregatedLanguage {
    display_name: String,
    aliases: BTreeSet<String>,
    file_extensions: BTreeSet<String>,
    packages: BTreeSet<LanguagePackageRef>,
}

pub(crate) fn language_index_bytes(submissions: &[Submission]) -> Result<Vec<u8>, String> {
    let mut languages = BTreeMap::<String, AggregatedLanguage>::new();
    for submission in submissions.iter().filter(|s| !s.revoked) {
        for language in &submission.manifest.languages {
            let entry =
                languages
                    .entry(language.id.clone())
                    .or_insert_with(|| AggregatedLanguage {
                        display_name: language.display_name.clone(),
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
            entry.aliases.extend(language.aliases.iter().cloned());
            entry
                .file_extensions
                .extend(language.file_extensions.iter().cloned());
            entry.packages.insert(LanguagePackageRef {
                id: submission.manifest.id.to_string(),
                version: submission.manifest.version.to_string(),
                lsp: language.has_lsp(),
                language_server: language.language_server.clone(),
            });
        }
    }

    let languages = languages
        .into_iter()
        .map(|(id, language)| LanguageIndexEntry {
            id,
            display_name: language.display_name,
            aliases: language.aliases.into_iter().collect(),
            file_extensions: language.file_extensions.into_iter().collect(),
            packages: language.packages.into_iter().collect(),
        })
        .collect();
    let index = LanguageIndex {
        schema_version: 2,
        languages,
    };
    let mut bytes = serde_json::to_vec_pretty(&index)
        .map_err(|error| format!("language index cannot be serialized: {error}"))?;
    bytes.push(b'\n');
    Ok(bytes)
}

fn is_false(value: &bool) -> bool {
    !value
}

#[cfg(test)]
#[path = "language_index_tests.rs"]
mod tests;
