#pragma once

#include <cstdint>

#include "db/database.hpp"

namespace urlmon {

inline std::int64_t last_insert_id(Database& db) {
  return db.query_row("SELECT last_insert_rowid()").get_int(0);
}

}  // namespace urlmon
