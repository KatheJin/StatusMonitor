"""HTTP success policy shared by stored checks and independent observations."""


def successful_status(status):
    return status is not None and 200 <= status < 400
