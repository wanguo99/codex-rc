"""Check clearing a device draft with one synthetic thread and no native writes."""

from single_target import run_single
from transcript_pair import ReaderTarget


class DeviceTarget(ReaderTarget):
    preview = False


if __name__ == "__main__":
    run_single(DeviceTarget, "profile_device_pair.mjs", __doc__)
