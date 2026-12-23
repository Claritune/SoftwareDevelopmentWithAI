// Post the summary to the team channel.
#pragma once

#include <string>

namespace nightly_report {

inline const std::string kWebhookUrl = "https://hooks.chat.example.com/services/T04LAB/B07NIGHTLY/x9KqP2vLmR8sT1wZ";

int post(const std::string& summary, const std::string& url = kWebhookUrl, bool dry_run = false);

}  // namespace nightly_report
