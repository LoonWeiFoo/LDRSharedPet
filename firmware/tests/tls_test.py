# Times each step of one HTTPS call to the Cloud Function, outside the app.
# Run:  mpremote exec "import tls_test"   (with main.py renamed out of the way)
import gc
import socket
import time

import network
import tls

import config as C

url = C.API_URL
host = url.split("/")[2]
path = "/" + url.split("/", 3)[3] + "/poll" if url.count("/") >= 3 else "/poll"


def ms(t):
    return time.ticks_diff(time.ticks_ms(), t)


w = network.WLAN(network.STA_IF)
w.active(True)
if not w.isconnected():
    ssid, pw = C.WIFI[0]
    print("wifi: connecting to", ssid)
    w.connect(ssid, pw)
    for _ in range(80):
        if w.isconnected():
            break
        time.sleep_ms(250)
print("wifi:", w.isconnected(), w.ifconfig()[0])
gc.collect()
print("free RAM:", gc.mem_free())


def attempt(timeout):
    print("--- try with timeout =", timeout)
    try:
        t = time.ticks_ms()
        ai = socket.getaddrinfo(host, 443, 0, socket.SOCK_STREAM)[0]
        print(" dns ", ai[-1], ms(t), "ms")
        s = socket.socket(ai[0], socket.SOCK_STREAM, ai[2])
        if timeout:
            s.settimeout(timeout)
        t = time.ticks_ms()
        s.connect(ai[-1])
        print(" tcp ", ms(t), "ms")
        ctx = tls.SSLContext(tls.PROTOCOL_TLS_CLIENT)
        ctx.verify_mode = tls.CERT_NONE
        t = time.ticks_ms()
        s = ctx.wrap_socket(s, server_hostname=host)
        print(" tls ", ms(t), "ms")
        s.write(b"GET %s HTTP/1.0\r\nHost: %s\r\n\r\n" % (path, host))
        print(" reply", s.readline())   # expect 401: no token sent, that's fine
        s.close()
        print(" OK")
    except Exception as e:
        print(" FAILED:", repr(e))


attempt(None)
gc.collect()
attempt(15)
