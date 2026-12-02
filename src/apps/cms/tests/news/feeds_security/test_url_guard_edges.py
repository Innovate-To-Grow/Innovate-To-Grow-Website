"""SSRF guard edge cases: malformed URLs, address classes, connect fallbacks and the pinned connection classes."""

import io
import socket
import urllib.request
from unittest.mock import MagicMock, patch

from django.test import SimpleTestCase

from apps.cms.services.news import url_guard
from apps.cms.services.news.url_guard import (
    OversizedNewsResponseError,
    UnsafeUrlError,
    _guarded_create_connection,
    read_bounded_response,
    validate_public_http_url,
)

GUARD = "apps.cms.services.news.url_guard"


def _addrinfo(*addresses, port=443):
    return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (addr, port)) for addr in addresses]


class ValidateUrlEdgeTests(SimpleTestCase):
    def assertUnsafe(self, url, message):
        with self.assertRaisesMessage(UnsafeUrlError, message):
            validate_public_http_url(url)

    def test_missing_host_and_bad_port_are_rejected(self):
        self.assertUnsafe("http:///feed", "URL must include a host.")
        self.assertUnsafe("http://example.com:99999/feed", "URL has an invalid port.")
        self.assertUnsafe("http://example.com:abc/feed", "URL has an invalid port.")

    def test_backslash_and_at_sign_tricks_count_as_credentials(self):
        for url in (
            "http://example.com\\@127.0.0.1/",
            "https://example.com@169.254.169.254/",
            "http://:pw@example.com/",
        ):
            with self.subTest(url=url):
                self.assertUnsafe(url, "URL must not contain credentials.")

    def test_every_non_public_address_class_is_rejected(self):
        for host in ("[::1]", "0.0.0.0", "224.0.0.1", "240.0.0.1", "[fe80::1]", "[::ffff:10.0.0.1]", "[fd00::1]"):
            with self.subTest(host=host):
                self.assertUnsafe(f"http://{host}/", "non-public address")

    def test_public_ip_literals_are_allowed_without_dns(self):
        with patch(f"{GUARD}.socket.getaddrinfo") as lookup:
            self.assertEqual(validate_public_http_url("https://93.184.216.34/x"), "https://93.184.216.34/x")
            self.assertEqual(
                validate_public_http_url("http://[::ffff:93.184.216.34]/"), "http://[::ffff:93.184.216.34]/"
            )
        lookup.assert_not_called()

    def test_resolution_uses_the_default_port_and_empty_answers_fail(self):
        with patch(f"{GUARD}.socket.getaddrinfo", return_value=_addrinfo("93.184.216.34")) as lookup:
            validate_public_http_url("https://example.com/feed")
        self.assertEqual(lookup.call_args.args[:2], ("example.com", 443))
        with patch(f"{GUARD}.socket.getaddrinfo", return_value=[]):
            self.assertUnsafe("http://example.com/", "Could not resolve host: example.com")
        with patch(f"{GUARD}.socket.getaddrinfo", side_effect=socket.gaierror("nxdomain")):
            self.assertUnsafe("http://nowhere.example/", "Could not resolve host: nowhere.example")


class GuardedConnectFallbackTests(SimpleTestCase):
    def test_falls_through_to_the_next_validated_address(self):
        sock = object()
        with (
            patch(f"{GUARD}.socket.getaddrinfo", return_value=_addrinfo("93.184.216.34", "93.184.216.35")),
            patch(f"{GUARD}.socket.create_connection", side_effect=[OSError("refused"), sock]) as connect,
        ):
            self.assertIs(_guarded_create_connection("example.com", 443, 5, None), sock)
        self.assertEqual(
            [call.args[0] for call in connect.call_args_list], [("93.184.216.34", 443), ("93.184.216.35", 443)]
        )

    def test_reraises_the_last_connect_error(self):
        with (
            patch(f"{GUARD}.socket.getaddrinfo", return_value=_addrinfo("93.184.216.34", "93.184.216.35")),
            patch(f"{GUARD}.socket.create_connection", side_effect=[OSError("first"), OSError("second")]),
            self.assertRaisesMessage(OSError, "second"),
        ):
            _guarded_create_connection("example.com", 443, 5, None)

    def test_one_private_answer_blocks_before_any_connect(self):
        with (
            patch(f"{GUARD}.socket.getaddrinfo", return_value=_addrinfo("93.184.216.34", "10.0.0.5")),
            patch(f"{GUARD}.socket.create_connection") as connect,
            self.assertRaises(UnsafeUrlError),
        ):
            _guarded_create_connection("example.com", 443, 5, None)
        connect.assert_not_called()

    def test_no_answers_is_unresolvable(self):
        with (
            patch(f"{GUARD}.socket.getaddrinfo", return_value=[]),
            self.assertRaisesMessage(UnsafeUrlError, "Could not"),
        ):
            _guarded_create_connection("example.com", 443, 5, None)


class PinnedConnectionClassTests(SimpleTestCase):
    def test_http_connection_uses_the_pinned_socket_and_tunnels(self):
        sock = MagicMock()
        connection = url_guard._GuardedHTTPConnection("example.com", 80, timeout=3)
        connection.set_tunnel("upstream.example", 8080)
        with (
            patch(f"{GUARD}._guarded_create_connection", return_value=sock) as create,
            patch.object(connection, "_tunnel") as tunnel,
        ):
            connection.connect()
        create.assert_called_once_with("example.com", 80, 3, None)
        self.assertIs(connection.sock, sock)
        tunnel.assert_called_once_with()

    def test_https_connection_keeps_sni_on_the_original_or_tunnel_host(self):
        for tunnel_host, expected in ((None, "example.com"), ("upstream.example", "upstream.example")):
            with self.subTest(tunnel_host=tunnel_host):
                context = MagicMock()
                connection = url_guard._GuardedHTTPSConnection("example.com", 443, timeout=3, context=context)
                if tunnel_host:
                    connection.set_tunnel(tunnel_host, 443)
                raw = MagicMock()
                with (
                    patch(f"{GUARD}._guarded_create_connection", return_value=raw),
                    patch.object(connection, "_tunnel"),
                ):
                    connection.connect()
                context.wrap_socket.assert_called_once_with(raw, server_hostname=expected)
                self.assertIs(connection.sock, context.wrap_socket.return_value)

    def test_handlers_open_through_the_pinned_connection_classes(self):
        request = urllib.request.Request("http://example.com/")
        with patch.object(urllib.request.AbstractHTTPHandler, "do_open", return_value="opened") as do_open:
            self.assertEqual(url_guard._GuardedHTTPHandler().http_open(request), "opened")
            self.assertEqual(url_guard._GuardedHTTPSHandler().https_open(request), "opened")
        self.assertIs(do_open.call_args_list[0].args[0], url_guard._GuardedHTTPConnection)
        self.assertIs(do_open.call_args_list[1].args[0], url_guard._GuardedHTTPSConnection)


class ReadBoundedResponseTests(SimpleTestCase):
    def test_exact_limit_is_accepted_and_one_more_byte_is_not(self):
        self.assertEqual(read_bounded_response(io.BytesIO(b"abcd"), max_bytes=4, label="Feed"), b"abcd")
        with self.assertRaisesMessage(OversizedNewsResponseError, "Feed exceeds the 3-byte response limit."):
            read_bounded_response(io.BytesIO(b"abcd"), max_bytes=3, label="Feed")
