#include "checker.hpp"

#include <gtest/gtest.h>

#include <atomic>
#include <cerrno>
#include <cstddef>
#include <stdexcept>
#include <string>
#include <string_view>
#include <thread>

#include <arpa/inet.h>
#include <netinet/in.h>
#include <poll.h>
#include <sys/socket.h>
#include <unistd.h>

namespace {

void unset_proxy_env() {
  ::unsetenv("http_proxy");
  ::unsetenv("https_proxy");
  ::unsetenv("HTTP_PROXY");
  ::unsetenv("HTTPS_PROXY");
  ::unsetenv("all_proxy");
  ::unsetenv("ALL_PROXY");
}

struct ProxyEnvGuard {
  ProxyEnvGuard() { unset_proxy_env(); }
};

const ProxyEnvGuard kProxyEnvGuard{};

bool send_all(int fd, const std::string& data) {
  std::size_t sent = 0;
  while (sent < data.size()) {
#if defined(MSG_NOSIGNAL)
    const int flags = MSG_NOSIGNAL;
#else
    const int flags = 0;
#endif
    const ssize_t n = ::send(fd, data.data() + sent, data.size() - sent, flags);
    if (n < 0) {
      if (errno == EINTR) {
        continue;
      }
      return false;
    }
    sent += static_cast<std::size_t>(n);
  }
  return true;
}

void ignore_sigpipe(int fd) {
#if defined(SO_NOSIGPIPE)
  int one = 1;
  ::setsockopt(fd, SOL_SOCKET, SO_NOSIGPIPE, &one, sizeof(one));
#else
  (void)fd;
#endif
}

bool could_be_http_method(std::string_view buf) {
  static constexpr std::string_view kMethods[] = {
      "GET ", "HEAD ", "POST ", "PUT ", "DELETE ", "OPTIONS ", "PATCH "};
  if (buf.empty()) {
    return false;
  }
  for (const std::string_view method : kMethods) {
    const std::size_t n = buf.size() < method.size() ? buf.size() : method.size();
    if (buf.substr(0, n) == method.substr(0, n)) {
      return true;
    }
  }
  return false;
}

std::string read_request(int fd, const std::atomic<bool>& stop) {
  std::string buf;
  char tmp[1024];
  while (!stop.load() && buf.find("\r\n\r\n") == std::string::npos && buf.size() < 8192) {
    if (!buf.empty() && !could_be_http_method(buf)) {
      break;
    }
    pollfd pfd{};
    pfd.fd = fd;
    pfd.events = POLLIN;
    const int rc = ::poll(&pfd, 1, 200);
    if (rc < 0) {
      if (errno == EINTR) {
        continue;
      }
      break;
    }
    if (rc == 0) {
      if (!buf.empty()) {
        break;
      }
      continue;
    }
    const ssize_t n = ::recv(fd, tmp, sizeof(tmp), 0);
    if (n <= 0) {
      break;
    }
    buf.append(tmp, static_cast<std::size_t>(n));
  }
  return buf;
}

std::string request_path(const std::string& request) {
  const std::size_t first = request.find(' ');
  if (first == std::string::npos) {
    return "/";
  }
  const std::size_t second = request.find(' ', first + 1);
  if (second == std::string::npos) {
    return request.substr(first + 1);
  }
  return request.substr(first + 1, second - first - 1);
}

std::string http_response(int status, const std::string& reason,
                          const std::string& extra_headers, const std::string& body) {
  std::string message = "HTTP/1.1 " + std::to_string(status) + " " + reason + "\r\n";
  message += extra_headers;
  message += "Content-Length: " + std::to_string(body.size()) + "\r\n";
  message += "Connection: close\r\n\r\n";
  message += body;
  return message;
}

void hold_until_close(int fd, const std::atomic<bool>& stop) {
  char buf[512];
  while (!stop.load()) {
    pollfd pfd{};
    pfd.fd = fd;
    pfd.events = POLLIN;
    const int rc = ::poll(&pfd, 1, 100);
    if (rc < 0) {
      if (errno == EINTR) {
        continue;
      }
      break;
    }
    if (rc == 0) {
      continue;
    }
    const ssize_t n = ::recv(fd, buf, sizeof(buf), 0);
    if (n <= 0) {
      break;
    }
  }
}

class LocalServer {
 public:
  enum class Mode { Http, Blackhole };

  explicit LocalServer(Mode mode) : mode_(mode) {
    listen_fd_ = ::socket(AF_INET, SOCK_STREAM, 0);
    if (listen_fd_ < 0) {
      throw std::runtime_error("socket");
    }
    int yes = 1;
    ::setsockopt(listen_fd_, SOL_SOCKET, SO_REUSEADDR, &yes, sizeof(yes));

    sockaddr_in addr{};
    addr.sin_family = AF_INET;
    addr.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    addr.sin_port = htons(0);
    if (::bind(listen_fd_, reinterpret_cast<sockaddr*>(&addr), sizeof(addr)) != 0) {
      ::close(listen_fd_);
      listen_fd_ = -1;
      throw std::runtime_error("bind");
    }
    if (::listen(listen_fd_, 16) != 0) {
      ::close(listen_fd_);
      listen_fd_ = -1;
      throw std::runtime_error("listen");
    }
    socklen_t len = sizeof(addr);
    if (::getsockname(listen_fd_, reinterpret_cast<sockaddr*>(&addr), &len) != 0) {
      ::close(listen_fd_);
      listen_fd_ = -1;
      throw std::runtime_error("getsockname");
    }
    port_ = ntohs(addr.sin_port);
    const int fd = listen_fd_;
    thread_ = std::thread([this, fd] { serve(fd); });
  }

  ~LocalServer() {
    stop_.store(true);
    if (listen_fd_ >= 0) {
      ::shutdown(listen_fd_, SHUT_RDWR);
      ::close(listen_fd_);
      listen_fd_ = -1;
    }
    if (thread_.joinable()) {
      thread_.join();
    }
  }

  LocalServer(const LocalServer&) = delete;
  LocalServer& operator=(const LocalServer&) = delete;

  int port() const { return port_; }

 private:
  void serve(int listen_fd) {
    while (!stop_.load()) {
      pollfd pfd{};
      pfd.fd = listen_fd;
      pfd.events = POLLIN;
      const int rc = ::poll(&pfd, 1, 100);
      if (rc < 0) {
        if (errno == EINTR) {
          continue;
        }
        break;
      }
      if (rc == 0) {
        continue;
      }
      const int client = ::accept(listen_fd, nullptr, nullptr);
      if (client < 0) {
        if (errno == EINTR) {
          continue;
        }
        if (stop_.load()) {
          break;
        }
        continue;
      }
      handle_client(client);
      ::close(client);
    }
  }

  void handle_client(int client) {
    ignore_sigpipe(client);
    if (mode_ == Mode::Blackhole) {
      hold_until_close(client, stop_);
      return;
    }

    const std::string request = read_request(client, stop_);
    if (request.find("\r\n\r\n") == std::string::npos || !could_be_http_method(request)) {
      send_all(client, "HTTP/1.0 200 OK\r\nContent-Length: 0\r\n\r\n");
      return;
    }

    const std::string path = request_path(request);
    if (path == "/ok") {
      send_all(client, http_response(200, "OK", "", "ok"));
      return;
    }
    if (path == "/down") {
      send_all(client, http_response(503, "Service Unavailable", "", ""));
      return;
    }
    if (path == "/loop") {
      const std::string location =
          "http://127.0.0.1:" + std::to_string(port_) + "/loop";
      send_all(client, http_response(302, "Found", "Location: " + location + "\r\n", ""));
      return;
    }
    if (path == "/ftp") {
      send_all(client,
               http_response(302, "Found", "Location: ftp://example.com/\r\n", ""));
      return;
    }
    send_all(client, http_response(404, "Not Found", "", ""));
  }

  Mode mode_;
  int listen_fd_ = -1;
  int port_ = 0;
  std::atomic<bool> stop_{false};
  std::thread thread_;
};

std::string url_on(int port, const std::string& path) {
  return "http://127.0.0.1:" + std::to_string(port) + path;
}

int closed_port() {
  const int fd = ::socket(AF_INET, SOCK_STREAM, 0);
  if (fd < 0) {
    throw std::runtime_error("socket");
  }
  sockaddr_in addr{};
  addr.sin_family = AF_INET;
  addr.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
  addr.sin_port = htons(0);
  if (::bind(fd, reinterpret_cast<sockaddr*>(&addr), sizeof(addr)) != 0) {
    ::close(fd);
    throw std::runtime_error("bind");
  }
  socklen_t len = sizeof(addr);
  if (::getsockname(fd, reinterpret_cast<sockaddr*>(&addr), &len) != 0) {
    ::close(fd);
    throw std::runtime_error("getsockname");
  }
  const int port = ntohs(addr.sin_port);
  ::close(fd);
  return port;
}

class curl : public ::testing::Test {
 protected:
  LocalServer server_{LocalServer::Mode::Http};
};

}  // namespace

TEST_F(curl, GetSuccessCapturesStatusAndLatency) {
  CurlChecker checker(10);
  const CheckResult result = checker.check(url_on(server_.port(), "/ok"));
  EXPECT_TRUE(result.ok);
  EXPECT_EQ(result.http_status, 200);
  EXPECT_GE(result.latency_ms, 0);
}

TEST_F(curl, HttpStatusAtLeast400) {
  CurlChecker checker(10);
  const CheckResult result = checker.check(url_on(server_.port(), "/down"));
  EXPECT_FALSE(result.ok);
  EXPECT_EQ(result.http_status, 503);
  EXPECT_EQ(reason_text(result), "HTTP 503");
}

TEST_F(curl, MoreThanTenRedirects) {
  CurlChecker checker(10);
  const CheckResult result = checker.check(url_on(server_.port(), "/loop"));
  EXPECT_FALSE(result.ok);
  EXPECT_EQ(result.http_status, 0);
  EXPECT_EQ(reason_text(result), "redirect limit");
}

TEST_F(curl, SilentConnectionTimesOut) {
  LocalServer server(LocalServer::Mode::Blackhole);
  CurlChecker checker(1);
  const CheckResult result = checker.check(url_on(server.port(), "/"));
  EXPECT_FALSE(result.ok);
  EXPECT_EQ(result.http_status, 0);
  EXPECT_EQ(reason_text(result), "timeout");
}

TEST_F(curl, RefusedPortIsConnectionError) {
  CurlChecker checker(10);
  const CheckResult result = checker.check(url_on(closed_port(), "/"));
  EXPECT_FALSE(result.ok);
  EXPECT_EQ(result.http_status, 0);
  EXPECT_EQ(reason_text(result), "connection error");
}

TEST_F(curl, UnresolvableNameIsDnsError) {
  CurlChecker checker(10);
  const CheckResult result = checker.check("http://no-such-host.invalid/");
  EXPECT_FALSE(result.ok);
  EXPECT_EQ(result.http_status, 0);
  EXPECT_EQ(reason_text(result), "DNS error");
}

TEST_F(curl, RedirectOffHttpIsConnectionError) {
  CurlChecker checker(10);
  const CheckResult result = checker.check(url_on(server_.port(), "/ftp"));
  EXPECT_FALSE(result.ok);
  EXPECT_EQ(result.http_status, 0);
  EXPECT_EQ(reason_text(result), "connection error");
}

TEST_F(curl, HttpsToPlainHttpPortIsTlsError) {
  CurlChecker checker(10);
  const std::string url = "https://127.0.0.1:" + std::to_string(server_.port()) + "/";
  const CheckResult result = checker.check(url);
  EXPECT_FALSE(result.ok);
  EXPECT_EQ(result.http_status, 0);
  EXPECT_EQ(reason_text(result), "TLS error");
}
