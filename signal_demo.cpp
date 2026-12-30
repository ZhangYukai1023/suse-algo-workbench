#include "signal_demo.hpp"
#include <algorithm>
#include <stdexcept>

Series smooth(const Series& x, unsigned window) {
    if (!window || window > x.size()) throw std::invalid_argument("window");
    Series y;
    double sum = 0;
    for (size_t i = 0; i < x.size(); ++i) {
        sum += x[i];
        if (i >= window) sum -= x[i-window];
        y.push_back(sum / std::min<size_t>(window, i+1));
    }
    return y;
}

Series scale(const Series& x, double gain, double offset) {
    Series y;
    for (double v : x) y.push_back(gain*v + offset);
    return y;
}
