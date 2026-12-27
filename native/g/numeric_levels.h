// Exact numeric encoding for a bounded, ordinary ndarray inference route.
#pragma once

#include <array>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <limits>
#include <string>
#include <vector>
#include <utility>
#include <pybind11/numpy.h>

namespace numeric_levels {
namespace py = pybind11;
using Index = py::ssize_t;

template<typename T>
T read(const char* item) {
    T value;
    std::memcpy(&value, item, sizeof(value));
    return value;
}

template<typename T>
bool plain_vector(const py::array& value) {
    return value.ndim() == 1 && value.dtype().equal(py::dtype::of<T>()) &&
           value.strides(0) == static_cast<Index>(sizeof(T));
}

struct Mapping {
    py::array owner;
    const char* data;
    bool compact;
};

struct Column {
    // Five binary-lifting probes cover all 32 intervals (31 cuts).
    std::array<double, 31> cut;
    std::uint16_t missing;
    std::vector<Mapping> mapped;
};

template<unsigned step>
unsigned advance(unsigned position, double value, const double* cuts) {
    const unsigned probe = position + step;
    return position + step * static_cast<unsigned>(value >= cuts[probe - 1]);
}

unsigned bin(double value, const double* cuts) {
    unsigned position = advance<16>(0, value, cuts);
    position = advance<8>(position, value, cuts);
    position = advance<4>(position, value, cuts);
    position = advance<2>(position, value, cuts);
    return advance<1>(position, value, cuts);
}

template<typename Input>
py::object encode_typed(const py::array& input, const py::list& schemas, const py::list& mappings) {
    const Index rows = input.shape(0), width = input.shape(1);
    if (rows < 1 || width < 1 || static_cast<Index>(py::len(schemas)) != width ||
        py::len(mappings) == 0) return py::none();

    std::vector<py::list> levels;
    for (auto object : mappings) {
        if (!PyList_CheckExact(object.ptr()) || static_cast<Index>(py::len(object)) != width)
            return py::none();
        levels.push_back(py::reinterpret_borrow<py::list>(object));
    }

    std::vector<Column> columns;
    columns.reserve(width);
    for (Index j = 0; j < width; ++j) {
        const auto object = schemas[j];
        if (!PyDict_CheckExact(object.ptr())) return py::none();
        auto schema = py::reinterpret_borrow<py::dict>(object);
        if (!schema.contains("thresholds") || !schema.contains("missing_bucket")) return py::none();
        const auto raw = schema["thresholds"];
        const auto missing = schema["missing_bucket"];
        if (!py::isinstance<py::array>(raw) || !PyLong_CheckExact(missing.ptr())) return py::none();
        auto cuts = py::reinterpret_borrow<py::array>(raw);
        if (!plain_vector<double>(cuts) || cuts.size() > 31) return py::none();
        const auto count = static_cast<unsigned>(cuts.size());
        const auto missing_value = missing.cast<long long>();
        if (missing_value != count + 1U) return py::none();

        Column column{};
        column.cut.fill(std::numeric_limits<double>::infinity());
        column.missing = static_cast<std::uint16_t>(missing_value);
        const auto* source = static_cast<const char*>(cuts.data());
        for (unsigned i = 0; i < count; ++i) {
            double edge = read<double>(source + i * sizeof(double));
            if (!std::isfinite(edge) || (i != 0 && edge < column.cut[i - 1])) return py::none();
            column.cut[i] = edge;
        }
        for (const auto& level : levels) {
            const auto mapped = level[j];
            if (!py::isinstance<py::array>(mapped)) return py::none();
            auto buffer = py::reinterpret_borrow<py::array>(mapped);
            const bool compact = plain_vector<std::uint8_t>(buffer);
            if ((!compact && !plain_vector<std::uint16_t>(buffer)) || buffer.size() <= column.missing)
                return py::none();
            column.mapped.push_back(Mapping{buffer, static_cast<const char*>(buffer.data()), compact});
        }
        columns.push_back(std::move(column));
    }

    py::list output;
    std::vector<std::uint16_t*> destinations;
    destinations.reserve(levels.size());
    for (size_t i = 0; i < levels.size(); ++i) {
        auto level = py::array_t<std::uint16_t>(py::array::ShapeContainer{rows, width});
        destinations.push_back(level.mutable_data());
        output.append(std::move(level));
    }
    // Visit features in the same order as the reference infinity validation.
    // Borrow storage only while holding the GIL, including when input is strided.
    const auto* base = static_cast<const char*>(input.data());
    const auto row_stride = input.strides(0), col_stride = input.strides(1);
    for (Index j = 0; j < width; ++j) {
        const auto& column = columns[j];
        for (Index i = 0; i < rows; ++i) {
            const double value = read<Input>(base + i * row_stride + j * col_stride);
            if (std::isinf(value))
                throw py::value_error("Input contains infinity in feature " + std::to_string(j) +
                                      "; infinities are not supported.");
            const unsigned fine = std::isnan(value) ? column.missing : bin(value, column.cut.data());
            for (size_t level = 0; level < levels.size(); ++level) {
                const auto& mapping = column.mapped[level];
                destinations[level][i * width + j] = mapping.compact
                    ? read<std::uint8_t>(mapping.data + fine)
                    : read<std::uint16_t>(mapping.data + fine * sizeof(std::uint16_t));
            }
        }
    }
    return output;
}

py::object encode(const py::array& input, const py::list& schemas, const py::list& mappings) {
    if (input.ndim() != 2) return py::none();
    if (input.dtype().equal(py::dtype::of<float>())) return encode_typed<float>(input, schemas, mappings);
    if (input.dtype().equal(py::dtype::of<double>())) return encode_typed<double>(input, schemas, mappings);
    return py::none();
}
}  // namespace numeric_levels
