"""enable() passes on the settings it does not name, so a connector's new plain setting needs no change here.

Every class a caller enables does, but the four that check an allow-list of their own. The two classes a
parent's enable() sets up take only what the parent names.
"""
import inspect
import typing
import unittest
from unittest import mock

import airbyte_client.helper as helper
from airbyte_client.helper import (
    AnecdoteConnection, AppStoreAMP, GenesysAudio, GenesysConversations, IntercomConversations, ZendeskSupport,
)

# Their enable() takes extra settings from a list it checks, and refuses any other.
OWN_ALLOW_LIST = {'GenesysAudio', 'GenesysConversations', 'SprinklrCases', 'SprinklrMentions'}
# Set up by a parent class's enable(), never by a caller.
SET_UP_BY_A_PARENT = {'IntercomConversationsMetadata', 'ZendeskSupportMetadataBase'}

ENABLED = {
    name: cls for name, cls in vars(helper).items()
    if inspect.isclass(cls) and issubclass(cls, AnecdoteConnection) and 'enable' in vars(cls)
}
PASSING_THROUGH = {
    name: cls for name, cls in ENABLED.items() if name not in OWN_ALLOW_LIST | SET_UP_BY_A_PARENT
}


def made_up(annotation):
    """A value of the kind a required parameter asks for."""
    origin = typing.get_origin(annotation)
    if origin is list:
        return ['x']
    if origin is not None:  # Mapping[str, Any]
        return {}
    return {int: 1, bool: False}.get(annotation, 'x')


def required_of(cls):
    parameters = list(inspect.signature(cls.enable).parameters.values())[4:]  # after self and the three call arguments
    return [made_up(p.annotation) for p in parameters if p.default is p.empty and p.kind is p.POSITIONAL_OR_KEYWORD]


def enabled(cls, *args, **settings):
    """The connection after enable(), and the source configuration it handed to connect()."""
    conn = cls.__new__(cls)  # no Airbyte needed: connect() is mocked
    conn.metadata_connection = mock.Mock(enable=mock.Mock(return_value=(None, None)))  # Intercom Conversations
    conn.metadata_handlers = {'users': mock.Mock(enable=mock.Mock(return_value=(None, None)))}  # Zendesk Support
    with mock.patch.object(cls, 'connect', return_value=(None, None)) as connect:
        conn.enable('ws', 'customer', 1, *(args or required_of(cls)), **settings)
    return conn, connect.call_args[0][3]


class PassThroughTest(unittest.TestCase):
    def test_every_class_a_caller_enables_takes_them_or_checks_its_own_list(self):
        takes = {
            name for name, cls in ENABLED.items()
            if any(p.kind is p.VAR_KEYWORD for p in inspect.signature(cls.enable).parameters.values())
        }
        # A new class joins one of the three groups: it passes on, checks its own list, or a parent sets it up.
        self.assertEqual(takes, set(PASSING_THROUGH) | OWN_ALLOW_LIST)
        self.assertEqual(set(ENABLED) - takes, SET_UP_BY_A_PARENT)
        self.assertEqual(len(PASSING_THROUGH), 41)

    def test_a_setting_enable_does_not_name_reaches_the_configuration(self):
        new = {'a_new_number': 0, 'a_new_switch': False, 'a_new_text': 'value', 'a_new_list': ['a', 'b']}
        for name, cls in PASSING_THROUGH.items():
            with self.subTest(cls=name):
                _, config = enabled(cls, **new)
                self.assertEqual({key: config.get(key, '<missing>') for key in new}, new)

    def test_one_given_as_none_is_left_out_and_the_rest_is_as_without_it(self):
        for name, cls in PASSING_THROUGH.items():
            with self.subTest(cls=name):
                _, plain = enabled(cls)
                _, config = enabled(cls, a_new_setting=None)
                self.assertNotIn('a_new_setting', config)
                self.assertEqual(set(config), set(plain))

    def test_a_key_enable_builds_itself_is_refused_not_overwritten(self):
        # App Store AMP builds zyte_api_key from proxy_config.
        with self.assertRaises(ValueError) as refused:
            enabled(AppStoreAMP, 'app', '123', proxy_config={'zyte_api_key': 'ours'}, zyte_api_key='another')
        self.assertIn('zyte_api_key', str(refused.exception))
        self.assertNotIn('another', str(refused.exception))
        # Given as None it sets nothing, so there is nothing to refuse.
        _, config = enabled(AppStoreAMP, 'app', '123', proxy_config={'zyte_api_key': 'ours'}, zyte_api_key=None)
        self.assertEqual(config['zyte_api_key'], 'ours')

    def test_a_side_connection_gets_only_what_its_parent_names(self):
        conn, config = enabled(IntercomConversations, 'token', a_new_setting=5)
        self.assertEqual(config['a_new_setting'], 5)
        self.assertEqual(conn.metadata_connection.enable.call_args.kwargs, {})
        self.assertNotIn(5, conn.metadata_connection.enable.call_args.args)

        conn, config = enabled(ZendeskSupport, 'sub', {'credentials': 'api_token'}, a_new_setting=5)
        self.assertEqual(config['a_new_setting'], 5)
        handler = conn.metadata_handlers['users']
        self.assertEqual(handler.enable.call_args.kwargs, {})
        self.assertNotIn(5, handler.enable.call_args.args)

    def test_the_classes_with_their_own_list_still_refuse_what_is_not_on_it(self):
        # The two Sprinklr classes: tests/test_connector_spec_parity.py.
        for cls in (GenesysAudio, GenesysConversations):
            with self.subTest(cls=cls.__name__):
                with self.assertRaises(ValueError):
                    enabled(cls, not_a_setting=1)


if __name__ == '__main__':
    unittest.main()
