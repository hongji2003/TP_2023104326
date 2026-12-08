#include <iostream>
#include <string>
#include <sstream>
#include "mini_json.h"
#include "analog_solver.h"
#include "digital_solver.h"

static std::string handle_request(const std::string& input) {
    try {
        mjson::Value req = mjson::parse(input);
        std::string domain = req.get_str("domain", "analog");
        mjson::Value res;
        if (domain == "digital") {
            res = digital::solve(req);
        } else {
            res = analog::solve(req);
        }
        return res.dump();
    } catch (const std::exception& e) {
        mjson::Value err = mjson::Value::make_object();
        err.set("status", "error");
        err.set("message", std::string(e.what()));
        return err.dump();
    }
}

int main(int argc, char* argv[]) {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);

    bool serve_mode = (argc > 1 && std::string(argv[1]) == "--serve");
    if (serve_mode) {
        std::string line;
        while (std::getline(std::cin, line)) {
            if (line.empty()) continue;
            if (line == "__QUIT__") break;
            std::cout << handle_request(line) << "\n" << std::flush;
        }
        return 0;
    }

    std::ostringstream ss;
    ss << std::cin.rdbuf();
    std::string input = ss.str();

    if (input.empty()) {
        std::cout << "{\"status\":\"error\",\"message\":\"Empty input\"}\n";
        return 1;
    }

    std::string out = handle_request(input);
    std::cout << out << "\n";
    return 0;
}
