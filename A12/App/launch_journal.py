"""Open the read-only training journal page without using a model."""
import webbrowser
from http.server import ThreadingHTTPServer
from server import UI, address

if __name__ == "__main__":
    with ThreadingHTTPServer((address,0),UI) as app:
        url="http://%s:%s/incident-journal" % app.server_address
        print(url,flush=True)
        webbrowser.open(url)
        try:
            app.serve_forever()
        except KeyboardInterrupt:
            pass
