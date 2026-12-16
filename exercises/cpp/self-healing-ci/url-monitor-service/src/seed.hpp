#pragma once

// Loads monitors from a JSON seed file at startup.
//
// The seed file is a JSON array of objects with the same fields as
// POST /api/v1/monitors. Loading is idempotent: an entry whose URL already
// exists in the database is left untouched, so restarting the service never
// duplicates monitors or overwrites changes made through the API.

#include <string>

#include "db/database.hpp"
#include "settings.hpp"

namespace urlmon {

// Creates the monitors listed in path; returns how many were created.
int load_seed_file(Database& db, const std::string& path, const Settings& settings);

}  // namespace urlmon
