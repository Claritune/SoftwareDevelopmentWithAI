#pragma once

#include "db/database.hpp"

namespace urlmon {

// Creates the tables if they do not exist yet (see ARCHITECTURE.md, Data model).
void init_schema(Database& db);

}  // namespace urlmon
