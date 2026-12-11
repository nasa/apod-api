"""
A micro-service passing back enhanced information from Astronomy
Picture of the Day (APOD).

Adapted from code in https://github.com/nasa/planetary-api
Dec 1, 2015 (written by Dan Hammer)

@author=danhammer
@author=bathomas @email=brian.a.thomas@nasa.gov
@author=jnbetancourt @email=jennifer.n.betancourt@nasa.gov

adapted for AWS Elastic Beanstalk deployment
@author=JustinGOSSES @email=justin.c.gosses@nasa.gov

@author=dcrendon @email=daniel.c.rendon@nasa.gov
"""

import logging
from datetime import date, datetime

import requests
from flask import Flask, current_app, jsonify, render_template, request
from flask_cors import CORS

app = Flask(__name__)
CORS(
    app,
    resources={
        r"/*": {"expose_headers": ["X-RateLimit-Limit", "X-RateLimit-Remaining"]}
    },
)

LOG = logging.getLogger(__name__)
# logging.basicConfig(level=logging.INFO)
logging.basicConfig(level=logging.DEBUG)

# this should reflect both this service and the backing
# assorted libraries
SERVICE_VERSION = "v1"
APOD_METHOD_NAME = "apod"
# APOD published its first image on 1995-06-16; dates before this have no entry.
APOD_FIRST_DATE = date(1995, 6, 16)
ALLOWED_APOD_FIELDS = [
    "concept_tags",
    "date",
    "hd",
    "count",
    "start_date",
    "end_date",
    "thumbs",
]
ALCHEMY_API_KEY = None
RESULTS_DICT = dict([])
try:
    with open("alchemy_api.key", "r") as f:
        ALCHEMY_API_KEY = f.read()
# except FileNotFoundError:
except IOError:
    LOG.info("WARNING: NO alchemy_api.key found, concept_tagging is NOT supported")


def _abort(code, msg, usage=True):
    if usage:
        msg += " " + _usage() + "'"

    response = jsonify(service_version=SERVICE_VERSION, msg=msg, code=code)
    response.status_code = code
    LOG.debug(str(response))

    return response


def _usage(joinstr="', '", prestr="'"):
    return (
        "Allowed request fields for "
        + APOD_METHOD_NAME
        + " method are "
        + prestr
        + joinstr.join(ALLOWED_APOD_FIELDS)
    )


def _validate(data):
    LOG.debug("_validate(data) called")
    for key in data:
        if key not in ALLOWED_APOD_FIELDS:
            return False
    return True


def _validate_date(input_date):
    """Validate a user-supplied APOD date and return it in legacy YYMMDD form.

    Accepts the documented ``YYYY-MM-DD`` format or the legacy ``YYMMDD`` form.
    Raises ``ValueError`` (surfaced to the client as HTTP 400) when the value
    cannot be parsed as a calendar date or falls outside the range APOD covers.
    This keeps a malformed ``date`` parameter from reaching the upstream request
    and surfacing to the caller as an opaque HTTP 500.

    :param input_date: the raw ``date`` query-string value
    :return: the date as a ``YYMMDD`` string
    """
    try:
        if "-" in input_date:
            parsed = datetime.strptime(input_date, "%Y-%m-%d").date()
        else:
            parsed = datetime.strptime(input_date, "%y%m%d").date()
    except (ValueError, TypeError):
        raise ValueError(
            "date must be a valid calendar date in YYYY-MM-DD format; "
            f"'{input_date}' could not be parsed"
        )

    today = date.today()
    if parsed < APOD_FIRST_DATE or parsed > today:
        raise ValueError(
            f"date must be between {APOD_FIRST_DATE.isoformat()} and "
            f"{today.isoformat()}"
        )

    return parsed.strftime("%y%m%d")


def _gen_date_after_date(start_date: datetime) -> datetime:
    import random
    from datetime import timedelta

    today = date.today()
    days_difference = (today - start_date).days
    random_days = random.randrange(1, days_difference)
    random_future_date = start_date + timedelta(days=random_days)
    return random_future_date


def _get_json_for_date(input_date):
    """
    This returns the JSON data for a specific date, which must be a string of the form YYYY-MM-DD. If date is None,
    then it defaults to the current date.
    :param input_date:
    :param use_concept_tags:
    :param thumbs:
    :return:
    """

    # get the date param
    data = requests.get(
        f"https://science.nasa.gov/wp-json/wp/v2/apod-basic/{input_date}"
    )
    json_response = data.json()

    # The upstream returns an error object (or an empty result) rather than an
    # APOD entry when no picture exists for the date. Guard against that so a
    # missing entry becomes a clean 404 instead of a KeyError / HTTP 500.
    if not isinstance(json_response, dict) or "hdurl" not in json_response:
        return _abort(
            404, "No APOD entry is available for the requested date.", usage=False
        )

    json_response["url"] = json_response["hdurl"]
    json_response["service_version"] = SERVICE_VERSION

    # return info as JSON
    return json_response


def _get_json_for_random_dates(count):
    """
    This returns the JSON data for a set of randomly chosen dates. The number of dates is specified by the count
    parameter
    :param count:
    :param use_concept_tags:
    :return:
    """
    if count > 25 or count <= 0:
        raise ValueError("Count must be positive and cannot exceed 25")

    all_data = []
    for i in range(count):
        rand_date = _gen_date_after_date(date(1995, 6, 16))
        format_date = str(rand_date).replace("-", "")[2:]
        data = requests.get(
            f"https://science.nasa.gov/wp-json/wp/v2/apod-basic/{format_date}"
        )

        # Handle case where no data is available
        if not data:
            continue

        json_response = data.json()
        json_response["url"] = json_response["hdurl"]
        json_response["service_version"] = SERVICE_VERSION

        all_data.append(json_response)

    return jsonify(all_data)


def _get_json_for_date_range(start_date, end_date):
    """
    This returns the JSON data for a range of dates, specified by start_date and end_date, which must be strings of the
    form YYYY-MM-DD. If end_date is None then it defaults to the current date.
    :param start_date:
    :param end_date:
    :param use_concept_tags:
    :return:
    """

    # validate input date
    start_dt = datetime.strptime(start_date, "%Y-%m-%d")

    # get the date param
    if not end_date:
        from datetime import timedelta

        # fall back to using day 25 days in the future to give a substantive response
        initial_day = datetime.strptime(start_date, "%Y-%m-%d")
        future_date = initial_day + timedelta(days=25)
        end_date = future_date.strftime("%Y-%m-%d")

    end_dt = datetime.strptime(end_date, "%Y-%m-%d")

    if start_dt > end_dt:
        raise ValueError("start_date cannot be after end_date")

    use_start_date = str(start_date).replace("-", "")[2:]
    use_end_date = str(end_date).replace("-", "")[2:]

    data = requests.get(
        f"https://science.nasa.gov/wp-json/wp/v2/apod-basic?date_from={use_start_date}&date_to={use_end_date}"
    )
    json_response = data.json()

    for item in json_response:
        item["url"] = item["hdurl"]
        item["service_version"] = SERVICE_VERSION

    # return info as JSON
    return json_response


#
# Endpoints
#


@app.route("/")
def home():
    return render_template(
        "home.html",
        version=SERVICE_VERSION,
        service_url=request.host,
        methodname=APOD_METHOD_NAME,
        usage=_usage(joinstr='", "', prestr='"') + '"',
    )


@app.route("/static/<asset_path>")
def serve_static(asset_path):
    return current_app.send_static_file(asset_path)


@app.route("/" + SERVICE_VERSION + "/" + APOD_METHOD_NAME + "/", methods=["GET"])
def apod():
    try:
        # app/json GET method
        args = request.args
        if not _validate(args):
            return _abort(400, "Bad Request: incorrect field passed.")

        input_date = args.get("date", "")  # use legacy date format

        count = args.get("count", "")

        start_date = args.get("start_date", "")  # date_from - remove dashes
        end_date = args.get("end_date", "")  # date_to - remove dashes

        if not count and not start_date and not end_date:
            if not input_date:
                input_date = date.today().strftime("%y%m%d")
            input_date = _validate_date(input_date)
            return _get_json_for_date(input_date)

        elif not input_date and not start_date and not end_date and count:
            return _get_json_for_random_dates(int(count))

        elif not count and not input_date and start_date:
            return _get_json_for_date_range(start_date, end_date)

        else:
            return _abort(400, "Bad Request: invalid field combination passed.")

    except ValueError as ve:
        return _abort(400, str(ve), False)

    except Exception as ex:
        etype = type(ex)
        if etype is ValueError or "BadRequest" in str(etype):
            return _abort(400, str(ex) + ".")
        else:
            LOG.error("Service Exception. Msg: " + str(type(ex)))
            return _abort(500, "Internal Service Error", usage=False)


@app.errorhandler(404)
def page_not_found(e):
    """
    Return a custom 404 error.
    """
    LOG.info("Invalid page request: " + str(e))
    return _abort(404, "Sorry, Nothing at this URL.", usage=True)


@app.errorhandler(500)
def app_error(e):
    """
    Return a custom 500 error.
    """
    return _abort(500, "Sorry, unexpected error: {}".format(e), usage=False)


if __name__ == "__main__":
    app.run("0.0.0.0", port=5000, debug=True)
