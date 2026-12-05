"""6 Dec: OpenCV 5 warned 'Targets are not supported by the new graph engine for now' at every face detector it built
(533 of the PC log's warning lines). OpenCV now logs errors only."""
from engine import clips


def test_opencv_logs_errors_only_once_a_detector_is_set_up():
    import cv2
    clips.quiet_cv2(cv2)
    assert cv2.utils.logging.getLogLevel() == cv2.utils.logging.LOG_LEVEL_ERROR


def test_an_opencv_without_its_logging_module_is_left_alone():
    clips.quiet_cv2(object())                       # no cv2.utils.logging: nothing to quiet, nothing raised
