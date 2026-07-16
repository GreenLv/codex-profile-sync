from __future__ import annotations

import pytest
import tomlkit

from codex_profile_sync.bundle import BundleError, load_bundle
from codex_profile_sync.config_engine import load_desired, merge_config


def test_common_and_platform_overlay_preserve_unmanaged_comments(bundle_factory):
    root = bundle_factory(
        managed=["web_search", "features.js_repl", "plugins.*"],
        common=(
            'web_search = "cached"\n'
            "[features]\n"
            "js_repl = false\n"
            "[plugins.alpha]\n"
            "enabled = true\n"
        ),
        platform='web_search = "live"\n',
    )
    bundle = load_bundle(root)
    desired = load_desired(bundle, "linux")
    original = '# keep this comment\nunmanaged = "local"\n[plugins.beta]\nenabled = true\n'
    rendered, state, changes, conflicts = merge_config(
        original, desired, bundle.managed_paths, bundle.remove_paths, {}
    )
    parsed = tomlkit.parse(rendered)
    assert parsed["web_search"] == "live"
    assert parsed["features"]["js_repl"] is False
    assert parsed["plugins"]["alpha"]["enabled"] is True
    assert parsed["plugins"]["beta"]["enabled"] is True
    assert parsed["unmanaged"] == "local"
    assert "# keep this comment" in rendered
    assert not conflicts
    assert set(state) == {"web_search", "features.js_repl", 'plugins."alpha"'}
    assert ("create", "web_search") in changes


def test_managed_path_must_exist(bundle_factory):
    root = bundle_factory(managed=["web_search"])
    bundle = load_bundle(root)
    with pytest.raises(BundleError, match="absent"):
        merge_config("", load_desired(bundle, "linux"), bundle.managed_paths, (), {})


def test_remove_unregistered_value_is_conflict(bundle_factory):
    root = bundle_factory(removed=["web_search"])
    bundle = load_bundle(root)
    rendered, _, changes, conflicts = merge_config(
        'web_search = "live"\n', load_desired(bundle, "linux"), (), bundle.remove_paths, {}
    )
    assert tomlkit.parse(rendered)["web_search"] == "live"
    assert not changes
    assert conflicts == [("web_search", "refusing to remove a config value not previously managed")]


@pytest.mark.parametrize(
    "manifest_path, source",
    [
        ("projects.alpha", "[projects.alpha]\ntrust_level = 'trusted'\n"),
        ("desktop.theme", "[desktop]\ntheme = 'dark'\n"),
        ("mcp_servers.node_repl", "[mcp_servers.node_repl]\ncommand = 'node'\n"),
    ],
)
def test_protected_config_is_rejected(bundle_factory, manifest_path, source):
    root = bundle_factory(managed=[manifest_path], common=source)
    with pytest.raises(BundleError, match="protected"):
        bundle = load_bundle(root)
        merge_config("", load_desired(bundle, "linux"), bundle.managed_paths, (), {})


def test_path_traversal_in_manifest_is_rejected(bundle_factory):
    root = bundle_factory()
    manifest = root / "sync.toml"
    manifest.write_text(manifest.read_text().replace("config/common.toml", "../private.toml"))
    with pytest.raises(BundleError, match="relative path"):
        load_bundle(root)


def test_wildcard_supports_quoted_child_names_with_dots(bundle_factory):
    root = bundle_factory(
        managed=["mcp_servers.*"],
        common='[mcp_servers."server.with.dot"]\ncommand = "example"\n',
    )
    bundle = load_bundle(root)
    rendered, state, _, conflicts = merge_config(
        "", load_desired(bundle, "linux"), bundle.managed_paths, (), {}
    )
    assert not conflicts
    assert tomlkit.parse(rendered)["mcp_servers"]["server.with.dot"]["command"] == "example"
    assert 'mcp_servers."server.with.dot"' in state
