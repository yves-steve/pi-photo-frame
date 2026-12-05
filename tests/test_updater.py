from pi_photo_frame.updater import is_newer, parse_version


def test_version_comparison() -> None:
    assert parse_version("v1.2.3") == (1, 2, 3)
    assert is_newer("v0.10.0", "0.9.0")
    assert not is_newer("v0.1.0", "0.1.0")
    assert not is_newer("garbage", "0.1.0")
