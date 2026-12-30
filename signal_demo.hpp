#pragma once
#include <vector>
using Series = std::vector<double>;
Series smooth(const Series& x, unsigned window);
Series scale(const Series& x, double gain, double offset);
