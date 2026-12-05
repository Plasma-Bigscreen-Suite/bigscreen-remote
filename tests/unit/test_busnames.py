import pytest

from bigscreen_remote import busnames

LONG = "a." + "b" * 253  # 255 characters, the longest name allowed


@pytest.mark.parametrize(
    "value",
    ["org.bigscreen.Glance", "org.kde.KWin", "a.b", "_a.b_c", "org.example-app.Service", "a.b-1.c", LONG],
)
def test_a_well_known_bus_name_is_taken(value):
    assert busnames.bus_name(value) == value


@pytest.mark.parametrize(
    "value",
    [
        "org",  # one element
        ":1.42",  # a unique name changes with every start
        "org.1example",  # an element starts with a digit
        "org..example",
        ".org.example",
        "org.example.",
        "org.exa mple",
        "org/example",
        "",
        LONG + "c",
        5,
        None,
    ],
)
def test_anything_else_is_not_a_bus_name(value):
    with pytest.raises(ValueError, match=r"service name such as org\.example\.Service"):
        busnames.bus_name(value)


@pytest.mark.parametrize("value", ["/", "/org/bigscreen/Glance", "/a", "/_1/b_2"])
def test_an_object_path_is_taken(value):
    assert busnames.object_path(value) == value


@pytest.mark.parametrize("value", ["", "org/x", "/org/", "//org", "/org//x", "/org/x-y", "/org.x", 1])
def test_anything_else_is_not_an_object_path(value):
    with pytest.raises(ValueError, match="object path such as /org/example/Service"):
        busnames.object_path(value)


@pytest.mark.parametrize("value", ["org.bigscreen.Glance", "org.freedesktop.DBus.Properties", "_a.b9"])
def test_an_interface_name_is_taken(value):
    assert busnames.interface_name(value) == value


@pytest.mark.parametrize("value", ["org", "org.example-app.X", "org.9x", "a.b.", LONG + "c", [], ""])
def test_anything_else_is_not_an_interface_name(value):
    with pytest.raises(ValueError, match=r"interface name such as org\.example\.Service"):
        busnames.interface_name(value)


@pytest.mark.parametrize("value", ["Execute", "State", "_x", "get_state", "a" * 255])
def test_a_member_name_is_taken(value):
    assert busnames.member_name(value) == value


@pytest.mark.parametrize("value", ["", "9x", "a.b", "a-b", "a" * 256, False])
def test_anything_else_is_not_a_member_name(value):
    with pytest.raises(ValueError, match="member name such as Execute"):
        busnames.member_name(value)
