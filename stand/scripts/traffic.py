import argparse
import http.client
import json
import time
from collections import Counter
from urllib.parse import urlsplit


class Round:
    def __init__(self, host, headers):
        self.host = host
        self.headers = {"Content-Type": "application/json", **headers}
        self.versions = Counter()
        self.failures = Counter()

    def call(self, method, path, expected_status, body=None, token=None):
        headers = dict(self.headers)
        if token:
            headers["Authorization"] = f"Bearer {token}"
        connection = http.client.HTTPConnection(self.host, timeout=5)
        try:
            connection.request(method, path, json.dumps(body) if body else None, headers)
            response = connection.getresponse()
            data = response.read()
        finally:
            connection.close()

        self.versions[response.getheader("X-App-Version", "none")] += 1
        if response.status != expected_status:
            self.failures[f"{method} {response.status}"] += 1
            return None
        return data

    def play(self):
        created = self.call("POST", "/api/links", 201, body={"target_url": "https://example.com"})
        if created:
            link = json.loads(created)
            slug = link["link"]["slug"]
            for _ in range(5):
                self.call("GET", f"/{slug}", 302)
            self.call("DELETE", f"/api/links/{slug}", 204, token=link["manage_token"])
        self.call("GET", "/no-such-link", 404)

    def summary(self):
        fields = [f"{version}={count}" for version, count in sorted(self.versions.items())]
        fields.append(f"err={self.failures.total()}")
        fields += [f"{kind}={count}" for kind, count in sorted(self.failures.items())]
        return " ".join(fields)


def parse_header(raw):
    name, value = raw.split(":", 1)
    return name.strip(), value.strip()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("url")
    parser.add_argument("-H", "--header", action="append", default=[])
    args = parser.parse_args()
    host = urlsplit(args.url).netloc
    headers = dict(map(parse_header, args.header))

    while True:
        current = Round(host, headers)
        try:
            current.play()
        except OSError as error:
            current.failures[type(error).__name__] += 1
        print(time.strftime("%H:%M:%S"), current.summary(), flush=True)
        time.sleep(1)


if __name__ == "__main__":
    main()
