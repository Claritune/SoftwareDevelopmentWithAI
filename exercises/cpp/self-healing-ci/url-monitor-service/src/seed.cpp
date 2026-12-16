#include "seed.hpp"

#include <filesystem>
#include <format>
#include <fstream>

#include "errors.hpp"
#include "logging.hpp"
#include "models/monitors.hpp"
#include "repositories/monitors.hpp"
#include "util/text.hpp"

namespace urlmon {
namespace {

constexpr Logger logger("app.seed");

std::string entry_url(const Json& entry) {
  if (!entry.is_object() || !entry.contains("url")) {
    return "None";
  }
  const Json& url = entry.at("url");
  return url.is_string() ? repr(url.get<std::string>()) : url.dump();
}

}  // namespace

int load_seed_file(Database& db, const std::string& path, const Settings& settings) {
  if (!std::filesystem::exists(path)) {
    logger.warning(std::format("seed_file_missing path={}", path));
    return 0;
  }

  std::ifstream in(path);
  const Json entries = Json::parse(in);
  logger.info(std::format("seed_load_started path={} entries={}", path, entries.size()));

  int created = 0;
  int existing = 0;
  int invalid = 0;
  for (std::size_t index = 0; index < entries.size(); ++index) {
    const Json& entry = entries[index];
    std::optional<MonitorCreate> data;
    try {
      data = MonitorCreate::from_json(entry, "");
    } catch (const ValidationError& error) {
      invalid += 1;
      logger.warning(std::format("seed_entry_invalid index={} url={} errors={} first_error={}",
                                 index, entry_url(entry), error.errors().size(),
                                 repr(error.errors().front().msg)));
      break;
    }
    try {
      const MonitorRow row = repo::create_monitor(db, *data, settings);
      created += 1;
      logger.info(std::format("seed_monitor_created monitor_id={} name={} url={} interval_s={}",
                              row.id, repr(row.display_name), row.url,
                              row.check_interval_seconds));
    } catch (const IntegrityError&) {
      existing += 1;
      logger.debug(std::format("seed_entry_exists index={} url={}", index, data->url));
      continue;
    }
  }

  logger.info(std::format("seed_load_finished path={} entries={} created={} existing={} invalid={}",
                          path, entries.size(), created, existing, invalid));
  return created;
}

}  // namespace urlmon
