#pragma once
#include <string>
#include <vector>
#include <map>
#include <sstream>
#include <stdexcept>
#include <cctype>
#include <cmath>
#include <iomanip>

namespace mjson {

class Value {
public:
    enum class Type { Null, Bool, Number, String, Array, Object };

    Type type = Type::Null;
    bool bool_val = false;
    double num_val = 0.0;
    std::string str_val;
    std::vector<Value> arr_val;
    std::map<std::string, Value> obj_val;

    Value() : type(Type::Null) {}
    Value(bool b) : type(Type::Bool), bool_val(b) {}
    Value(int i) : type(Type::Number), num_val(static_cast<double>(i)) {}
    Value(double d) : type(Type::Number), num_val(d) {}
    Value(const char* s) : type(Type::String), str_val(s) {}
    Value(const std::string& s) : type(Type::String), str_val(s) {}

    static Value make_object() { Value v; v.type = Type::Object; return v; }
    static Value make_array() { Value v; v.type = Type::Array; return v; }

    bool has(const std::string& k) const {
        return type == Type::Object && obj_val.find(k) != obj_val.end();
    }

    const Value& get(const std::string& k) const {
        static Value null_v;
        if (type != Type::Object) return null_v;
        auto it = obj_val.find(k);
        return (it != obj_val.end()) ? it->second : null_v;
    }

    double get_num(const std::string& k, double def = 0.0) const {
        const auto& v = get(k);
        return (v.type == Type::Number) ? v.num_val : def;
    }

    int get_int(const std::string& k, int def = 0) const {
        const auto& v = get(k);
        return (v.type == Type::Number) ? static_cast<int>(std::llround(v.num_val)) : def;
    }

    bool get_bool(const std::string& k, bool def = false) const {
        const auto& v = get(k);
        return (v.type == Type::Bool) ? v.bool_val : def;
    }

    std::string get_str(const std::string& k, const std::string& def = "") const {
        const auto& v = get(k);
        return (v.type == Type::String) ? v.str_val : def;
    }

    void set(const std::string& k, const Value& v) {
        if (type != Type::Object) type = Type::Object;
        obj_val[k] = v;
    }

    void push(const Value& v) {
        if (type != Type::Array) type = Type::Array;
        arr_val.push_back(v);
    }

    std::string dump() const {
        std::ostringstream oss;
        dump_to(oss);
        return oss.str();
    }

private:
    static std::string escape_str(const std::string& s) {
        std::ostringstream o;
        o << '"';
        for (unsigned char c : s) {
            switch (c) {
                case '"': o << "\\\""; break;
                case '\\': o << "\\\\"; break;
                case '\b': o << "\\b"; break;
                case '\f': o << "\\f"; break;
                case '\n': o << "\\n"; break;
                case '\r': o << "\\r"; break;
                case '\t': o << "\\t"; break;
                default:
                    if (c < 0x20) {
                        o << "\\u" << std::hex << std::setw(4) << std::setfill('0') << (int)c << std::dec;
                    } else {
                        o << c;
                    }
            }
        }
        o << '"';
        return o.str();
    }

    void dump_to(std::ostringstream& oss) const {
        switch (type) {
            case Type::Null: oss << "null"; break;
            case Type::Bool: oss << (bool_val ? "true" : "false"); break;
            case Type::Number:
                if (std::isnan(num_val) || std::isinf(num_val)) oss << "0.0";
                else oss << std::setprecision(10) << num_val;
                break;
            case Type::String: oss << escape_str(str_val); break;
            case Type::Array: {
                oss << '[';
                for (size_t i = 0; i < arr_val.size(); ++i) {
                    if (i > 0) oss << ',';
                    arr_val[i].dump_to(oss);
                }
                oss << ']';
                break;
            }
            case Type::Object: {
                oss << '{';
                bool first = true;
                for (const auto& kv : obj_val) {
                    if (!first) oss << ',';
                    first = false;
                    oss << escape_str(kv.first) << ':';
                    kv.second.dump_to(oss);
                }
                oss << '}';
                break;
            }
        }
    }
};

class Parser {
public:
    explicit Parser(const std::string& src) : s(src), pos(0) {}

    Value parse() {
        skip_ws();
        Value v = parse_value();
        skip_ws();
        return v;
    }

private:
    const std::string& s;
    size_t pos;

    void skip_ws() {
        while (pos < s.size() && std::isspace(static_cast<unsigned char>(s[pos]))) ++pos;
    }

    char peek() const {
        return (pos < s.size()) ? s[pos] : '\0';
    }

    Value parse_value() {
        skip_ws();
        char c = peek();
        if (c == '{') return parse_object();
        if (c == '[') return parse_array();
        if (c == '"') return Value(parse_string());
        if (c == 't') { pos += 4; return Value(true); }
        if (c == 'f') { pos += 5; return Value(false); }
        if (c == 'n') { pos += 4; return Value(); }
        return parse_number();
    }

    std::string parse_string() {
        if (peek() == '"') ++pos;
        std::string out;
        while (pos < s.size()) {
            char c = s[pos++];
            if (c == '"') break;
            if (c == '\\' && pos < s.size()) {
                char e = s[pos++];
                switch (e) {
                    case '"': out.push_back('"'); break;
                    case '\\': out.push_back('\\'); break;
                    case '/': out.push_back('/'); break;
                    case 'b': out.push_back('\b'); break;
                    case 'f': out.push_back('\f'); break;
                    case 'n': out.push_back('\n'); break;
                    case 'r': out.push_back('\r'); break;
                    case 't': out.push_back('\t'); break;
                    default: out.push_back(e); break;
                }
            } else {
                out.push_back(c);
            }
        }
        return out;
    }

    Value parse_number() {
        size_t start = pos;
        if (peek() == '-') ++pos;
        while (pos < s.size() && std::isdigit(static_cast<unsigned char>(s[pos]))) ++pos;
        if (pos < s.size() && s[pos] == '.') {
            ++pos;
            while (pos < s.size() && std::isdigit(static_cast<unsigned char>(s[pos]))) ++pos;
        }
        if (pos < s.size() && (s[pos] == 'e' || s[pos] == 'E')) {
            ++pos;
            if (pos < s.size() && (s[pos] == '+' || s[pos] == '-')) ++pos;
            while (pos < s.size() && std::isdigit(static_cast<unsigned char>(s[pos]))) ++pos;
        }
        double val = std::stod(s.substr(start, pos - start));
        return Value(val);
    }

    Value parse_array() {
        ++pos; // '['
        Value arr = Value::make_array();
        skip_ws();
        if (peek() == ']') { ++pos; return arr; }
        while (pos < s.size()) {
            arr.push(parse_value());
            skip_ws();
            if (peek() == ',') { ++pos; continue; }
            if (peek() == ']') { ++pos; break; }
            break;
        }
        return arr;
    }

    Value parse_object() {
        ++pos; // '{'
        Value obj = Value::make_object();
        skip_ws();
        if (peek() == '}') { ++pos; return obj; }
        while (pos < s.size()) {
            skip_ws();
            std::string key = parse_string();
            skip_ws();
            if (peek() == ':') ++pos;
            Value val = parse_value();
            obj.set(key, val);
            skip_ws();
            if (peek() == ',') { ++pos; continue; }
            if (peek() == '}') { ++pos; break; }
            break;
        }
        return obj;
    }
};

inline Value parse(const std::string& src) {
    Parser p(src);
    return p.parse();
}

} // namespace mjson
