def test_version_is_a_string():
    import bigscreen_remote

    assert isinstance(bigscreen_remote.__version__, str)
