"""Web addresses outside this PC, always with the other side's certificate checked.

Python on Windows checks against the certificates Windows keeps. One that has
expired there can get in the way of a good one: "certificate has expired", while
the browser opens the same site. So the list of certifi (Mozilla's, which comes
with Hellrider) goes first. Windows' own is asked only when that one does not know
the signer, as with a virus scanner or an office network that signs for itself.
An answer that neither can vouch for is refused.
"""

import functools
import ssl
import urllib.error
import urllib.request

import certifi


@functools.cache
def _ours() -> ssl.SSLContext:
    return ssl.create_default_context(cafile=certifi.where())


def unverified(e: BaseException) -> bool:
    """Whether this went wrong because nobody could vouch for the other side."""
    return isinstance(e, ssl.SSLCertVerificationError) or isinstance(getattr(e, "reason", None), ssl.SSLCertVerificationError)


def urlopen(req, timeout: float):
    try:
        return urllib.request.urlopen(req, timeout=timeout, context=_ours())
    except urllib.error.URLError as e:
        if not unverified(e):
            raise
        first = e
    try:
        return urllib.request.urlopen(req, timeout=timeout, context=ssl.create_default_context())
    except urllib.error.HTTPError:
        raise                                        # vouched for, and it said no
    except urllib.error.URLError as e:
        raise e if not unverified(e) else first
