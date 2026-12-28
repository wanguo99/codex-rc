"""Send one fixed synthetic message while its device has a pending unversioned mark."""

from reading_send_pair import PreparedDelivery
from single_target import run_single


if __name__ == "__main__":
    run_single(PreparedDelivery, "reading_pending_send_pair.mjs", __doc__)
