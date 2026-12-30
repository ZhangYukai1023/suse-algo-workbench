#include "signal_demo.hpp"
#include <iostream>
#include <iomanip>
#include <string>
#include <cmath>
#include <stdexcept>

int main(int argc, char** argv) {
    if (argc != 2) return 2;
    try {
        std::string name(argv[1]);
        unsigned n;
        if (!(std::cin >> n) || n == 0 || n > 4096) return 2;
        Series x(n), y;
        for (auto& v : x)
            if (!(std::cin >> v) || !std::isfinite(v)) return 2;
        if (name == "smooth") {
            unsigned window;
            if (!(std::cin >> window)) return 2;
            y = smooth(x, window);
        } else if (name == "scale") {
            double gain, offset;
            if (!(std::cin >> gain >> offset)) return 2;
            y = scale(x, gain, offset);
        } else return 2;
        std::cout << std::setprecision(17);
        for (double v : y) {
            if (!std::isfinite(v)) return 3;
            std::cout << v << '\n';
        }
        return 0;
    } catch (const std::exception& e) {
        std::cerr << e.what() << '\n';
        return 1;
    }
}
