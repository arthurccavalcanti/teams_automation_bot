from teams_automation_bot.config import get_settings


def test_get_settings_singleton():
    a = get_settings()
    b = get_settings()
    assert a is b
