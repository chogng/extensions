//! Signed stdio runtime lock. A flat list includes every transitive dependency.
//! Registry origins and installation semantics are fixed by the host.
use std::collections::{BTreeMap, BTreeSet};
use std::sync::LazyLock;

use semver::VersionReq;
use serde::Deserialize;
use serde::Serialize;

use crate::model::DownloadArtifact;

#[derive(Debug, Clone, Copy, PartialEq, Eq, Deserialize, Serialize)]
#[serde(rename_all = "lowercase")]
enum RuntimeKind {
    Python,
    Node,
}

#[derive(Default, Copy, Clone, PartialEq, Eq, Deserialize, Serialize)]
#[serde(rename_all = "lowercase")]
enum DependencySource {
    #[default]
    Registry,
    Bundled,
}

#[derive(Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct RuntimeLock {
    #[serde(rename = "type")]
    kind: RuntimeKind,
    version: String,
    #[serde(default, rename = "dependencySource")]
    dependency_source: DependencySource,
    dependencies: Vec<Dependency>,
}

#[derive(Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
struct Dependency {
    name: String,
    version: String,
    artifacts: Vec<Artifact>,
}

#[derive(Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
struct Artifact {
    target: String,
    sha256: String,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    wheel: Option<String>,
}

static ARCHIVE_SIZES: LazyLock<BTreeMap<String, u64>> = LazyLock::new(|| {
    serde_json::from_str(include_str!("../../../policy/mcp-archive-sizes.json"))
        .expect("invalid MCP archive size index")
});

impl RuntimeLock {
    fn dependencies_from(&self, source: DependencySource) -> &[Dependency] {
        if self.dependency_source == source {
            &self.dependencies
        } else {
            &[]
        }
    }

    pub(crate) fn downloads(&self) -> impl Iterator<Item = Vec<DownloadArtifact>> {
        self.dependencies_from(DependencySource::Registry)
            .iter()
            .map(|dep| {
                dep.artifacts
                    .iter()
                    .map(|file| DownloadArtifact {
                        target: file.target.clone(),
                        sha256: file.sha256.clone(),
                        size_bytes: ARCHIVE_SIZES.get(&file.sha256).copied(),
                    })
                    .collect()
            })
    }

    /// Check every target at publication, including targets other than the publisher's.
    pub(crate) fn bundled_archives(&self) -> impl Iterator<Item = (String, &str)> {
        let extension = match self.kind {
            RuntimeKind::Python => "whl",
            RuntimeKind::Node => "tgz",
        };
        self.dependencies_from(DependencySource::Bundled)
            .iter()
            .flat_map(|dep| &dep.artifacts)
            .map(move |file| {
                (
                    format!("mcp-dependencies/{}.{extension}", file.sha256),
                    file.sha256.as_str(),
                )
            })
    }

    pub(crate) fn validate(&self, command: &str) -> Result<(), &'static str> {
        let extension = command.rsplit_once('.').map(|(_, ext)| ext);
        if !matches!(
            (self.kind, extension),
            (RuntimeKind::Python, Some("py")) | (RuntimeKind::Node, Some("js" | "mjs" | "cjs"))
        ) {
            return Err("MCP runtime does not match the packaged command");
        }
        if self.version.len() > 64
            || VersionReq::parse(&self.version).map_or(true, |req| req.comparators.is_empty())
            || self.dependencies.len() > 128
        {
            return Err("MCP runtime requires a version constraint and at most 128 dependencies");
        }
        let mut names = BTreeSet::new();
        for dep in &self.dependencies {
            if !valid_name(self.kind, &dep.name) || !names.insert(&dep.name) {
                return Err("invalid or duplicate MCP dependency name");
            }
            if semver::Version::parse(&dep.version).is_err()
                || dep.version.len() > 64
                || !dep
                    .version
                    .bytes()
                    .all(|c| c.is_ascii_alphanumeric() || b".-".contains(&c))
                || dep.artifacts.is_empty()
                || dep.artifacts.len() > 16
            {
                return Err("MCP dependencies require exact versions and pinned artifacts");
            }
            let mut targets = BTreeSet::new();
            for file in &dep.artifacts {
                if !matches!(
                    file.target.as_str(),
                    "any"
                        | "x86_64-pc-windows-msvc"
                        | "aarch64-pc-windows-msvc"
                        | "x86_64-apple-darwin"
                        | "aarch64-apple-darwin"
                        | "x86_64-unknown-linux-gnu"
                        | "aarch64-unknown-linux-gnu"
                        | "x86_64-unknown-linux-musl"
                        | "aarch64-unknown-linux-musl"
                ) || (file.target == "any" && dep.artifacts.len() != 1)
                    || !targets.insert(&file.target)
                    || !hex(&file.sha256, 64)
                {
                    return Err("invalid MCP dependency target or SHA-256");
                }
                match (self.kind, &file.wheel) {
                    (RuntimeKind::Node, None) if file.target == "any" => {}
                    (RuntimeKind::Python, Some(wheel)) if valid_wheel(wheel, dep, &file.target) => {
                    }
                    _ => {
                        return Err(
                            "expected a matching PyPI wheel path or a portable npm tarball",
                        );
                    }
                }
            }
        }
        Ok(())
    }
}

fn valid_name(kind: RuntimeKind, name: &str) -> bool {
    fn component(value: &str) -> bool {
        value.starts_with(|c: char| c.is_ascii_alphanumeric())
            && !value.ends_with('.')
            && value != "node_modules"
            && value
                .bytes()
                .all(|c| c.is_ascii_lowercase() || c.is_ascii_digit() || b"._-".contains(&c))
    }
    name.len() <= 128
        && match kind {
            RuntimeKind::Python => {
                component(name)
                    && !name.contains(['_', '.'])
                    && !name.contains("--")
                    && !name.ends_with('-')
            }
            RuntimeKind::Node => {
                component(name)
                    || name
                        .strip_prefix('@')
                        .and_then(|tail| tail.split_once('/'))
                        .is_some_and(|(scope, package)| component(scope) && component(package))
            }
        }
}

fn hex(s: &str, len: usize) -> bool {
    s.len() == len
        && s.bytes()
            .all(|c| c.is_ascii_hexdigit() && !c.is_ascii_uppercase())
}

fn valid_wheel(wheel: &str, dep: &Dependency, target: &str) -> bool {
    let parts: Vec<_> = wheel.split('/').collect();
    let [a, b, rest, file] = parts.as_slice() else {
        return false;
    };
    hex(a, 2)
        && hex(b, 2)
        && hex(rest, 60)
        && file.len() <= 255
        && file
            .bytes()
            .all(|c| c.is_ascii_alphanumeric() || b"._-".contains(&c))
        && file.starts_with(&format!("{}-{}-", dep.name.replace('-', "_"), dep.version))
        && file
            .strip_suffix(".whl")
            .and_then(|stem| stem.rsplit_once('-'))
            .is_some_and(|(_, platforms)| {
                platforms
                    .split('.')
                    .any(|tag| matches_platform(tag, target))
            })
}

fn matches_platform(tag: &str, target: &str) -> bool {
    let Some((arch, platform)) = target.split_once('-') else {
        return target == "any" && tag == "any";
    };
    match platform {
        "pc-windows-msvc" => matches!(
            (arch, tag),
            ("x86_64", "win_amd64") | ("aarch64", "win_arm64")
        ),
        "apple-darwin" => {
            tag.starts_with("macosx_")
                && (tag.ends_with("_universal2")
                    || (arch == "aarch64" && tag.ends_with("_arm64"))
                    || (arch == "x86_64" && tag.ends_with("_x86_64")))
        }
        "unknown-linux-gnu" => tag.starts_with("manylinux") && tag.ends_with(arch),
        "unknown-linux-musl" => tag.starts_with("musllinux") && tag.ends_with(arch),
        _ => false,
    }
}

#[cfg(test)]
mod tests {
    use super::RuntimeLock;
    use serde_json::json;

    #[test]
    fn portable_node_lock_requires_exact_versions_and_integrity() {
        let lock = json!({
            "type":"node", "version":">=20", "dependencies":[{
                "name":"@example/tool","version":"1.0.0",
                "artifacts":[{"target":"any","sha256":"f".repeat(64)}]
            }]
        });
        let check = |value| {
            serde_json::from_value::<RuntimeLock>(value)
                .is_ok_and(|lock| lock.validate("server/test.mjs").is_ok())
        };
        assert!(check(lock.clone()));
        for (pointer, bad) in [
            ("/version", json!("*")),
            ("/type", json!("python")),
            ("/dependencies/0/name", json!("../other")),
            ("/dependencies/0/version", json!("latest")),
            ("/dependencies/0/artifacts/0/sha256", json!("not-a-digest")),
            ("/dependencies/0/artifacts/0/target", json!("unknown")),
        ] {
            let mut changed = lock.clone();
            *changed.pointer_mut(pointer).unwrap() = bad;
            assert!(!check(changed), "{pointer}");
        }
        let mut changed = lock.clone();
        changed["dependencies"][0]["url"] = json!("https://example.com");
        assert!(!check(changed));
        let mut duplicate = lock.clone();
        duplicate["dependencies"]
            .as_array_mut()
            .unwrap()
            .push(lock["dependencies"][0].clone());
        assert!(!check(duplicate));
    }

    #[test]
    fn python_locks_bind_the_wheel_to_the_name_and_version() {
        let mut lock: RuntimeLock = serde_json::from_value(json!({
            "type":"python","version":"~3.13.0","dependencies":[{
                "name":"some-tool", "version":"1.2.3",
                "artifacts":[{"target":"any", "sha256":"a".repeat(64),
                    "wheel": format!("aa/bb/{}/some_tool-1.2.3-py3-none-any.whl","1".repeat(60))}]
            }]
        }))
        .unwrap();
        assert!(lock.validate("server/main.py").is_ok());
        assert!(lock.validate("server/main.js").is_err());
        lock.dependencies[0].artifacts[0].target = "aarch64-pc-windows-msvc".into();
        lock.dependencies[0].artifacts[0].wheel = Some(format!(
            "aa/bb/{}/some_tool-1.2.3-cp313-cp313-win_amd64.whl",
            "1".repeat(60)
        ));
        assert!(lock.validate("server/main.py").is_err());
        lock.dependencies[0].artifacts[0].target = "x86_64-pc-windows-msvc".into();
        assert!(lock.validate("server/main.py").is_ok());
        lock.dependencies[0].version = "1.2.4".into();
        assert!(lock.validate("server/main.py").is_err());
    }
}
