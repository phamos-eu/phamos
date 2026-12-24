# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""HTTP requests that another thread can end (#2483).

The timeout of `requests` starts again with every piece of data, so a server that sends its answer
in small pieces keeps a request alive as long as it likes. A time limit between two reads doesn't
help either: one read waits until it has all it asked for. Shutting down the socket ends both.
"""

import socket
import threading

import requests
from requests.adapters import HTTPAdapter


class CancellableSession(requests.Session):
	"""For one request at a time. Nothing of frappe in here, it runs in a thread of its own."""

	def __init__(self):
		super().__init__()
		self._lock = threading.Lock()
		self._socket = None
		self._cancelled = False
		for scheme in ("https://", "http://"):
			self.mount(scheme, _Adapter(self._connected))

	def run(self, question, *args):
		"""Call `question(session, *args)`, for a thread, and close the session after it."""
		with self:
			return question(self, *args)

	def cancel(self):
		"""End the request that is running and refuse new connections. The request then fails in its
		own thread. One that is still connecting fails as soon as it is connected, or at its timeout."""
		with self._lock:
			self._cancelled = True
			if self._socket:
				try:
					# not SSLSocket.shutdown: that one pulls the TLS state away under a running read
					socket.socket.shutdown(self._socket, socket.SHUT_RDWR)
				except OSError:
					pass  # over already

	def _connected(self, connection):
		with self._lock:
			# the socket itself: the connection forgets it when the server won't keep it open
			self._socket = connection.sock
			if self._cancelled:
				connection.close()
				raise requests.ConnectionError("Cancelled")


class _Adapter(HTTPAdapter):
	"""Tells about each connection that is opened."""

	def __init__(self, connected):
		self._connected = connected
		super().__init__()

	def init_poolmanager(self, *args, **kwargs):
		super().init_poolmanager(*args, **kwargs)
		self._watch(self.poolmanager)

	def proxy_manager_for(self, proxy, **kwargs):
		known = proxy in self.proxy_manager
		manager = super().proxy_manager_for(proxy, **kwargs)
		if not known:
			self._watch(manager)
		return manager

	def _watch(self, manager):
		connected = self._connected

		def watched(pool):
			class Connection(pool.ConnectionCls):
				def connect(self):
					super().connect()
					connected(self)

			return type(pool.__name__, (pool,), {"ConnectionCls": Connection})

		manager.pool_classes_by_scheme = {
			scheme: watched(pool) for scheme, pool in manager.pool_classes_by_scheme.items()
		}
