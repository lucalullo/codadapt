#include <cstdint>
#include <utility>
#include <vector>

#include <pybind11/numpy.h>
#include <pybind11/pybind11.h>

namespace py = pybind11;
using UInt16 = std::uint16_t;
using Index = py::ssize_t;

struct Mapping {
    py::array owner;
    const UInt16* values;
    Index size;
};

static bool canonical(const py::array& array, Index ndim) {
    return array.ndim() == ndim && array.dtype().equal(py::dtype::of<UInt16>()) &&
           (array.flags() & py::array::c_style) != 0 &&
           reinterpret_cast<std::uintptr_t>(array.data()) % alignof(UInt16) == 0;
}

static py::object remap_all_rows(const py::array& finest, const py::list& levels) {
    if (!canonical(finest, 2)) return py::none();
    const Index rows = finest.shape(0);
    const Index width = finest.shape(1);
    if (rows == 0 || width == 0) return py::none();

    std::vector<std::vector<Mapping>> maps;
    maps.reserve(py::len(levels));
    for (auto object : levels) {
        if (!PyList_CheckExact(object.ptr()) || static_cast<Index>(py::len(object)) != width)
            return py::none();
        auto level = py::reinterpret_borrow<py::list>(object);
        auto& current = maps.emplace_back();
        current.reserve(width);
        for (auto column : level) {
            if (!py::isinstance<py::array>(column)) return py::none();
            auto map = py::reinterpret_borrow<py::array>(column);
            if (!canonical(map, 1)) return py::none();
            current.push_back({map, static_cast<const UInt16*>(map.data()), map.size()});
        }
    }

    py::list output;
    const auto* source = static_cast<const UInt16*>(finest.data());
    for (const auto& level : maps) {
        const auto* cell = source;
        auto encoded = py::array_t<UInt16>(py::array::ShapeContainer{rows, width});
        auto* destination = encoded.mutable_data();
        for (Index row = 0; row < rows; ++row) {
            for (const auto& map : level) {
                const UInt16 bucket = *cell++;
                if (bucket >= map.size) throw py::index_error("Code bucket outside buffer");
                *destination++ = map.values[bucket];
            }
        }
        output.append(std::move(encoded));
    }
    return output;
}

void bind_mixed_remap(py::module_& module) {
    module.def("remap_all_rows", &remap_all_rows);
}
