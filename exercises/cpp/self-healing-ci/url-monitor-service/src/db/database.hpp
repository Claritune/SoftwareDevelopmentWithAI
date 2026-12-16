#pragma once

// Thin SQLite wrapper shared by the API and the scheduler.
//
// One Database object wraps one SQLite connection. Every call takes the
// connection's lock, so the object can be used from several threads; calls
// from different threads interleave between calls, not within one. The lock
// is granted in arrival order (FairMutex).
//
// Transactions follow the DB-API convention: a write statement (INSERT, UPDATE,
// DELETE, REPLACE) opens a transaction if none is open, and the caller ends it
// with commit(). Reads never open one.

#include <cstdint>
#include <memory>
#include <mutex>
#include <optional>
#include <stdexcept>
#include <string>
#include <string_view>
#include <variant>
#include <vector>

#include "util/fair_mutex.hpp"

struct sqlite3;

namespace urlmon {

using DbValue = std::variant<std::nullptr_t, std::int64_t, double, std::string>;
using DbParams = std::vector<DbValue>;

template <typename T>
DbValue nullable(const std::optional<T>& value) {
  if (!value) {
    return nullptr;
  }
  return DbValue{*value};
}

class DbError : public std::runtime_error {
 public:
  using std::runtime_error::runtime_error;
};

// A constraint was violated (UNIQUE, NOT NULL, ...).
class IntegrityError : public DbError {
 public:
  using DbError::DbError;
};

class DbRow {
 public:
  DbRow(std::shared_ptr<const std::vector<std::string>> columns, std::vector<DbValue> values);

  [[nodiscard]] const DbValue& at(std::string_view column) const;
  [[nodiscard]] const DbValue& at(std::size_t index) const;

  // Typed accessors. get_int/get_text throw DbError when the value is NULL.
  [[nodiscard]] std::int64_t get_int(std::string_view column) const;
  [[nodiscard]] std::int64_t get_int(std::size_t index) const;
  [[nodiscard]] std::optional<std::int64_t> get_optional_int(std::string_view column) const;
  [[nodiscard]] std::string get_text(std::string_view column) const;
  [[nodiscard]] std::optional<std::string> get_optional_text(std::string_view column) const;

 private:
  [[nodiscard]] std::string column_name(std::size_t index) const;

  std::shared_ptr<const std::vector<std::string>> columns_;
  std::vector<DbValue> values_;
};

struct ExecResult {
  std::int64_t rows_affected = 0;
  // sqlite3_last_insert_rowid() read right after this statement, under the
  // same lock: the id of the row this statement inserted.
  std::int64_t last_row_id = 0;
};

class Database {
 public:
  explicit Database(const std::string& path);
  ~Database();
  Database(const Database&) = delete;
  Database& operator=(const Database&) = delete;

  void execute_script(const std::string& sql);
  ExecResult execute(std::string_view sql, const DbParams& params = {});
  std::vector<DbRow> query(std::string_view sql, const DbParams& params = {});
  std::optional<DbRow> query_one(std::string_view sql, const DbParams& params = {});
  // Like query_one, for statements that always return a row (COUNT(*), ...).
  // Throws DbError if there is none.
  DbRow query_row(std::string_view sql, const DbParams& params = {});
  void commit();

 private:
  sqlite3* db_ = nullptr;
  FairMutex mutex_;
};

}  // namespace urlmon
