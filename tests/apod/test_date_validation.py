#!/bin/sh/python
# coding= utf-8
import logging
import unittest
from datetime import date, timedelta
from unittest.mock import MagicMock, patch

import application

logging.basicConfig(level=logging.DEBUG)


class TestValidateDate(unittest.TestCase):
    """_validate_date should accept good dates and reject malformed/out-of-range
    ones with a ValueError (which the handler turns into an HTTP 400)."""

    def test_accepts_iso_format(self):
        self.assertEqual(application._validate_date("2017-03-22"), "170322")

    def test_accepts_legacy_yymmdd(self):
        self.assertEqual(application._validate_date("170322"), "170322")

    def test_rejects_non_date_string(self):
        with self.assertRaises(ValueError):
            application._validate_date("not-a-date")

    def test_rejects_impossible_calendar_date(self):
        with self.assertRaises(ValueError):
            application._validate_date("2017-13-45")

    def test_rejects_date_before_first_apod(self):
        with self.assertRaises(ValueError):
            application._validate_date("1995-06-15")

    def test_rejects_future_date(self):
        future = (date.today() + timedelta(days=1)).strftime("%Y-%m-%d")
        with self.assertRaises(ValueError):
            application._validate_date(future)


class TestGetJsonForDateMissingEntry(unittest.TestCase):
    """_get_json_for_date should return a 404 (not raise) when the upstream
    response has no APOD entry, rather than a KeyError surfacing as a 500."""

    @patch("application._abort")
    @patch("application.requests")
    def test_missing_hdurl_returns_404(self, mock_requests, mock_abort):
        mock_response = MagicMock()
        mock_response.json.return_value = {"code": "rest_no_route"}
        mock_requests.get.return_value = mock_response

        application._get_json_for_date("170322")

        mock_abort.assert_called_once()
        self.assertEqual(mock_abort.call_args.args[0], 404)

    @patch("application._abort")
    @patch("application.requests")
    def test_list_body_returns_404(self, mock_requests, mock_abort):
        mock_response = MagicMock()
        mock_response.json.return_value = []
        mock_requests.get.return_value = mock_response

        application._get_json_for_date("170322")

        mock_abort.assert_called_once()
        self.assertEqual(mock_abort.call_args.args[0], 404)


if __name__ == "__main__":
    unittest.main()
