"""SFTP connector — stub. Configurable and listed in the catalog; operations report why they can't run."""

from importlib.util import find_spec

from prodoc.connectors.base import ConnectorError, DataConnector


def installed() -> bool:
    return find_spec("paramiko") is not None


class SftpConnector(DataConnector):
    provider = "sftp"

    def __init__(self, **_settings):
        pass

    def _unavailable(self):
        if not installed():
            return ConnectorError("SFTP connector not installed — pip install paramiko.")
        return ConnectorError("SFTP connector is not implemented yet.")

    async def list_objects(self, prefix=None, limit=1000):
        raise self._unavailable()

    async def read(self, key, max_bytes):
        raise self._unavailable()

    async def _check(self):
        raise self._unavailable()
