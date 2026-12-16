#include "db/database.hpp"

#include <sqlite3.h>

#include <cctype>
#include <format>

#include "util/text.hpp"

namespace urlmon {
namespace {

[[noreturn]] void throw_db_error(sqlite3* db, std::string_view context) {
  const int code = sqlite3_errcode(db);
  const std::string message =
      context.empty() ? sqlite3_errmsg(db) : std::format("{}: {}", context, sqlite3_errmsg(db));
  if ((code & 0xff) == SQLITE_CONSTRAINT) {
    throw IntegrityError(message);
  }
  throw DbError(message);
}

class Statement {
 public:
  Statement(sqlite3* db, std::string_view sql) : db_(db) {
    if (sqlite3_prepare_v2(db, sql.data(), static_cast<int>(sql.size()), &stmt_, nullptr) !=
        SQLITE_OK) {
      throw_db_error(db, "");
    }
  }
  ~Statement() { sqlite3_finalize(stmt_); }
  Statement(const Statement&) = delete;
  Statement& operator=(const Statement&) = delete;

  void bind(const DbParams& params) {
    for (std::size_t i = 0; i < params.size(); ++i) {
      const int index = static_cast<int>(i) + 1;
      int rc = SQLITE_OK;
      const DbValue& value = params[i];
      if (std::holds_alternative<std::nullptr_t>(value)) {
        rc = sqlite3_bind_null(stmt_, index);
      } else if (const auto* number = std::get_if<std::int64_t>(&value)) {
        rc = sqlite3_bind_int64(stmt_, index, *number);
      } else if (const auto* real = std::get_if<double>(&value)) {
        rc = sqlite3_bind_double(stmt_, index, *real);
      } else {
        const auto& text = std::get<std::string>(value);
        rc = sqlite3_bind_text(stmt_, index, text.c_str(), static_cast<int>(text.size()),
                               SQLITE_TRANSIENT);
      }
      if (rc != SQLITE_OK) {
        throw_db_error(db_, "bind");
      }
    }
  }

  // Returns true while a row is available.
  bool step() {
    const int rc = sqlite3_step(stmt_);
    if (rc == SQLITE_ROW) {
      return true;
    }
    if (rc == SQLITE_DONE) {
      return false;
    }
    throw_db_error(db_, "");
  }

  [[nodiscard]] std::shared_ptr<const std::vector<std::string>> columns() const {
    auto names = std::make_shared<std::vector<std::string>>();
    const int count = sqlite3_column_count(stmt_);
    for (int i = 0; i < count; ++i) {
      names->emplace_back(sqlite3_column_name(stmt_, i));
    }
    return names;
  }

  [[nodiscard]] std::vector<DbValue> row() const {
    std::vector<DbValue> values;
    const int count = sqlite3_column_count(stmt_);
    values.reserve(static_cast<std::size_t>(count));
    for (int i = 0; i < count; ++i) {
      switch (sqlite3_column_type(stmt_, i)) {
        case SQLITE_NULL:
          values.emplace_back(nullptr);
          break;
        case SQLITE_INTEGER:
          values.emplace_back(static_cast<std::int64_t>(sqlite3_column_int64(stmt_, i)));
          break;
        case SQLITE_FLOAT:
          values.emplace_back(sqlite3_column_double(stmt_, i));
          break;
        default: {
          const auto* text = reinterpret_cast<const char*>(sqlite3_column_text(stmt_, i));
          values.emplace_back(std::string(text, static_cast<std::size_t>(sqlite3_column_bytes(stmt_, i))));
          break;
        }
      }
    }
    return values;
  }

 private:
  sqlite3* db_;
  sqlite3_stmt* stmt_ = nullptr;
};

bool is_write_statement(std::string_view sql) {
  while (!sql.empty() && std::isspace(static_cast<unsigned char>(sql.front())) != 0) {
    sql.remove_prefix(1);
  }
  const std::string head = to_lower(sql.substr(0, 7));
  return head.starts_with("insert") || head.starts_with("update") ||
         head.starts_with("delete") || head.starts_with("replace");
}

}  // namespace

DbRow::DbRow(std::shared_ptr<const std::vector<std::string>> columns, std::vector<DbValue> values)
    : columns_(std::move(columns)), values_(std::move(values)) {}

const DbValue& DbRow::at(std::string_view column) const {
  for (std::size_t i = 0; i < columns_->size(); ++i) {
    if ((*columns_)[i] == column) {
      return values_[i];
    }
  }
  throw DbError(std::format("no such column in result row: '{}'", column));
}

const DbValue& DbRow::at(std::size_t index) const {
  if (index >= values_.size()) {
    throw DbError(std::format("column index {} out of range", index));
  }
  return values_[index];
}

std::string DbRow::column_name(std::size_t index) const {
  return index < columns_->size() ? (*columns_)[index] : std::to_string(index);
}

std::int64_t DbRow::get_int(std::string_view column) const {
  const DbValue& value = at(column);
  if (const auto* number = std::get_if<std::int64_t>(&value)) {
    return *number;
  }
  if (std::holds_alternative<std::nullptr_t>(value)) {
    throw DbError(std::format("column '{}' is NULL, expected an integer", column));
  }
  throw DbError(std::format("column '{}' does not hold an integer", column));
}

std::int64_t DbRow::get_int(std::size_t index) const {
  return get_int(std::string_view(column_name(index)));
}

std::optional<std::int64_t> DbRow::get_optional_int(std::string_view column) const {
  if (std::holds_alternative<std::nullptr_t>(at(column))) {
    return std::nullopt;
  }
  return get_int(column);
}

std::string DbRow::get_text(std::string_view column) const {
  const DbValue& value = at(column);
  if (const auto* text = std::get_if<std::string>(&value)) {
    return *text;
  }
  if (std::holds_alternative<std::nullptr_t>(value)) {
    throw DbError(std::format("column '{}' is NULL, expected text", column));
  }
  throw DbError(std::format("column '{}' does not hold text", column));
}

std::optional<std::string> DbRow::get_optional_text(std::string_view column) const {
  if (std::holds_alternative<std::nullptr_t>(at(column))) {
    return std::nullopt;
  }
  return get_text(column);
}

Database::Database(const std::string& path) {
  const int flags = SQLITE_OPEN_READWRITE | SQLITE_OPEN_CREATE | SQLITE_OPEN_FULLMUTEX;
  if (sqlite3_open_v2(path.c_str(), &db_, flags, nullptr) != SQLITE_OK) {
    const std::string message =
        std::format("unable to open database file '{}': {}", path, sqlite3_errmsg(db_));
    sqlite3_close(db_);
    db_ = nullptr;
    throw DbError(message);
  }
  sqlite3_busy_timeout(db_, 5000);
  // Durable commits on every platform: on macOS fsync() does not flush the
  // drive's cache, so SQLite needs fullfsync to do what fsync does on Linux.
  sqlite3_exec(db_, "PRAGMA fullfsync = ON", nullptr, nullptr, nullptr);
}

Database::~Database() {
  if (db_ != nullptr) {
    sqlite3_close_v2(db_);
  }
}

void Database::execute_script(const std::string& sql) {
  std::lock_guard lock(mutex_);
  char* error = nullptr;
  if (sqlite3_exec(db_, sql.c_str(), nullptr, nullptr, &error) != SQLITE_OK) {
    const std::string message = error != nullptr ? error : "unknown error";
    sqlite3_free(error);
    throw DbError(message);
  }
}

ExecResult Database::execute(std::string_view sql, const DbParams& params) {
  std::lock_guard lock(mutex_);
  if (is_write_statement(sql) && sqlite3_get_autocommit(db_) != 0) {
    if (sqlite3_exec(db_, "BEGIN", nullptr, nullptr, nullptr) != SQLITE_OK) {
      throw_db_error(db_, "BEGIN");
    }
  }
  Statement stmt(db_, sql);
  stmt.bind(params);
  while (stmt.step()) {
  }
  return ExecResult{sqlite3_changes64(db_), sqlite3_last_insert_rowid(db_)};
}

std::vector<DbRow> Database::query(std::string_view sql, const DbParams& params) {
  std::lock_guard lock(mutex_);
  Statement stmt(db_, sql);
  stmt.bind(params);
  std::vector<DbRow> rows;
  std::shared_ptr<const std::vector<std::string>> columns;
  while (stmt.step()) {
    if (!columns) {
      columns = stmt.columns();
    }
    rows.emplace_back(columns, stmt.row());
  }
  return rows;
}

std::optional<DbRow> Database::query_one(std::string_view sql, const DbParams& params) {
  auto rows = query(sql, params);
  if (rows.empty()) {
    return std::nullopt;
  }
  return std::move(rows.front());
}

DbRow Database::query_row(std::string_view sql, const DbParams& params) {
  auto row = query_one(sql, params);
  if (!row) {
    throw DbError(std::format("query returned no row: {}", sql));
  }
  return std::move(*row);
}

void Database::commit() {
  std::lock_guard lock(mutex_);
  if (sqlite3_get_autocommit(db_) == 0) {
    if (sqlite3_exec(db_, "COMMIT", nullptr, nullptr, nullptr) != SQLITE_OK) {
      throw_db_error(db_, "COMMIT");
    }
  }
}

}  // namespace urlmon
