# Connection Pools

While the top-level API provides convenience functions for working with `httpcore`,
in practice you'll almost always want to take advantage of the connection pooling
functionality that it provides.

To do so, instantiate a pool instance, and use it to send requests:

```python
import httpcore

http = httpcore.ConnectionPool()
r = http.request("GET", "https://www.example.com/")

print(r)
# <Response [200]>
```

Connection pools support the same `.request()` and `.stream()` APIs [as described in the Quickstart](../quickstart).

We can observe the benefits of connection pooling with a simple script like so:

```python
import httpcore
import time


http = httpcore.ConnectionPool()
for counter in range(5):
    started = time.time()
    response = http.request("GET", "https://www.example.com/")
    complete = time.time()
    print(response, "in %.3f seconds" % (complete - started))
```

The output *should* demonstrate the initial request as being substantially slower than the subsequent requests:

```
<Response [200]> in {0.529} seconds
<Response [200]> in {0.096} seconds
<Response [200]> in {0.097} seconds
<Response [200]> in {0.095} seconds
<Response [200]> in {0.098} seconds
```

This is to be expected. Once we've established a connection to `"www.example.com"` we're able to reuse it for following requests.

## Configuration

The connection pool instance is also the main point of configuration. Let's take a look at the various options that it provides:

### SSL configuration

* `ssl_context`: An SSL context to use for verifying connections.
                 If not specified, the default `httpcore.default_ssl_context()`
                 will be used.

### Pooling configuration

* `max_connections`: The maximum number of concurrent HTTP connections that the pool
                     should allow. Any attempt to send a request on a pool that would
                     exceed this amount will block until a connection is available.
* `max_keepalive_connections`: The maximum number of idle HTTP connections that will
                               be maintained in the pool.
* `keepalive_expiry`: The duration in seconds that an idle HTTP connection may be
                      maintained for before being expired from the pool.

### HTTP version support

* `http1`: A boolean indicating if HTTP/1.1 requests should be supported by the connection
           pool. Defaults to `True`.
* `http2`: A boolean indicating if HTTP/2 requests should be supported by the connection
           pool. Defaults to `False`.
* `isolate_h2_headers`: A boolean indicating whether HTTP/2 header compression history should
                       be kept separate per request group. Defaults to `False`. When enabled
                       (`http2=True, isolate_h2_headers=True`), requests select a group with
                       the `"h2_header_scope"` extension; see
                       [Isolating HTTP/2 header compression by group](#isolating-http2-header-compression-by-group).

### Other options

* `retries`: The maximum number of retries when trying to establish a connection.
* `local_address`: Local address to connect from. Can also be used to connect using
                   a particular address family. Using `local_address="0.0.0.0"` will
                   connect using an `AF_INET` address (IPv4), while using `local_address="::"`
                   will connect using an `AF_INET6` address (IPv6).
* `uds`: Path to a Unix Domain Socket to use instead of TCP sockets.
* `network_backend`: A backend instance to use for handling network I/O.
* `socket_options`: Socket options that have to be included in the TCP socket when the connection was established.

## Isolating HTTP/2 header compression by group

When several business groups share a single connection pool against the same
site, their HTTP/2 header compression (HPACK dynamic table) histories can be
kept separate. Enable this with `isolate_h2_headers=True` together with
`http2=True`:

```python
import httpcore

pool = httpcore.ConnectionPool(http2=True, isolate_h2_headers=True)

response = pool.request(
    "GET",
    "https://example.com/",
    extensions={"h2_header_scope": b"team-a"},
)
```

The asynchronous pool accepts the same option and extension:

```python
import httpcore

pool = httpcore.AsyncConnectionPool(http2=True, isolate_h2_headers=True)

response = await pool.request(
    "GET",
    "https://example.com/",
    extensions={"h2_header_scope": b"team-a"},
)
```

Use `pool.stream(...)` / `async with pool.stream(...)` with the same
`extensions` mapping when you need to stream the response body.

### Group names

The `"h2_header_scope"` value must be a `bytes` instance:

* between **1 and 64 bytes** long;
* containing only ASCII letters (`A-Z`, `a-z`), digits (`0-9`), dots (`.`),
  underscores (`_`) or hyphens (`-`);
* matched **case sensitively**, so `b"team-a"` and `b"Team-A"` are different
  groups.

Requests that omit `"h2_header_scope"` (or pass `None`) belong to one shared
**default group**, which is independent of every named group. An empty group
name is not valid.

### How isolation works

Each group is served by its own connections to the origin. Every HTTP/2
connection therefore has its own HPACK encoder and dynamic table, so a header
block only ever references dynamic-table entries that earlier requests of the
same group wrote on that connection — including references to an indexed field
name. Repeated requests of the same group still benefit from compression: on a
fresh connection whose peer allows a 4096-byte dynamic table, two identical
`GET https://example.com/` requests carrying only
`headers={"x-scope-demo": "sample"}` encode the second request as a reference to
the dynamic entry the first request wrote for that field.

The group is resolved **before the request is enqueued** and captured on the
pool request. Connection assignment and header encoding both use that captured
group, so mutating `request.extensions["h2_header_scope"]` while the request is
waiting in the queue has no effect on its routing or compression context.

Connection limits still apply globally: the total number of connections never
exceeds `max_connections`. Connections are keyed by `(origin, group)`. When the
single available slot is occupied by another group's idle connection, the pool
closes that idle connection and opens one for the waiting group — so with
`max_connections=1`, the next group can complete as soon as the previous group's
response has been fully consumed or closed. Concurrent requests of the same
group multiplex over that group's HTTP/2 connection; responses already in
progress remain readable (or can be closed by the caller), and requests that
cannot be assigned yet still honour the usual `timeout={"pool": ...}` wait
timeout and raise `httpcore.PoolTimeout` when it expires.

If ALPN negotiates HTTP/1.1 for an HTTPS connection, requests are sent normally
over HTTP/1.1; group-scoped connection assignment applies to those connections
too.

### Validation and errors

With `isolate_h2_headers=True`, the following configurations and requests raise
`ValueError` before any network bytes are sent for the request:

* constructing the pool with a `proxy` (proxied connections are not supported in
  isolated mode);
* constructing the pool without `http2=True` (for example the default
  `http2=False`);
* requesting a non-`https://` URL (for example `http://` or `ws://`);
* a missing or malformed `"h2_header_scope"` value (wrong type, empty, longer
  than 64 bytes, or containing characters outside `[A-Za-z0-9._-]`).

When `isolate_h2_headers=False` (the default), behaviour is unchanged and the
`"h2_header_scope"` extension is ignored.

## Pool lifespans

Because connection pools hold onto network resources, careful developers may want to ensure that instances are properly closed once they are no longer required.

Working with a single global instance isn't a bad idea for many use case, since the connection pool will automatically be closed when the `__del__` method is called on it:

```python
# This is perfectly fine for most purposes.
# The connection pool will automatically be closed when it is garbage collected,
# or when the Python interpreter exits.
http = httpcore.ConnectionPool()
```

However, to be more explicit around the resource usage, we can use the connection pool within a context manager:

```python
with httpcore.ConnectionPool() as http:
    ...
```

Or else close the pool explicitly:

```python
http = httpcore.ConnectionPool()
try:
    ...
finally:
    http.close()
```

## Thread and task safety

Connection pools are designed to be thread-safe. Similarly, when using `httpcore` in an async context connection pools are task-safe.

This means that you can have a single connection pool instance shared by multiple threads.

---

# Reference

## `httpcore.ConnectionPool`

::: httpcore.ConnectionPool
    handler: python
    rendering:
        show_source: False
