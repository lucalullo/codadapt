// Included by memory_read.cpp. Keep the GIL while inspecting and reading buffers.
// The plan owns array references, and refreshes borrowed addresses before use.

struct MatrixView {
    py::array owner;
    const char* data;
    Index rows, row_stride, col_stride;

    MatrixView(py::handle object, Index width) {
        if (!py::isinstance<py::array>(object)) throw py::type_error("Expected encoded ndarray");
        owner = py::reinterpret_borrow<py::array>(object);
        if (owner.ndim() != 2 || owner.shape(1) != width || !owner.dtype().equal(py::dtype::of<std::uint16_t>()))
            throw py::type_error("Invalid encoded matrix for plan");
        rows = owner.shape(0);
        row_stride = owner.strides(0);
        col_stride = owner.strides(1);
        data = static_cast<const char*>(owner.data());
    }

    std::uint16_t bucket(Index row, Index col) const {
        return load<std::uint16_t>(data + row * row_stride + col * col_stride);
    }
};

// Use the original nested integer maps, gathering directly from the saved fine
// matrix. Duplicate and unsorted row IDs retain their caller-provided order.
py::list remap_rows(py::array fine_array, py::handle row_ids, py::sequence mappings) {
    if (fine_array.ndim() != 2) throw py::type_error("Expected a matrix of fine codes");
    const Index width = fine_array.shape(1);
    const MatrixView fine(fine_array, width);
    const Code rows(row_ids);
    std::vector<Index> selected;
    selected.reserve(rows.size);
    for (Index i = 0; i < rows.size; ++i) {
        const auto row = rows.at(i);
        if (row >= static_cast<std::uint64_t>(fine.rows)) throw py::value_error("Row outside bound input");
        selected.push_back(static_cast<Index>(row));
    }

    py::list result;
    for (auto object : mappings) {
        auto level = py::reinterpret_borrow<py::sequence>(object);
        if (static_cast<Index>(py::len(level)) != width) throw py::value_error("Invalid mapping width");
        // Packed OVR snapshots narrow mapping arrays where the range permits.
        std::vector<Code> views;
        views.reserve(width);
        for (auto column : level) views.emplace_back(column);
        auto array = py::array_t<std::uint16_t>(py::array::ShapeContainer{rows.size, width});
        auto* out = array.mutable_data();
        for (const Index row : selected)
            for (Index j = 0; j < width; ++j)
                *out++ = static_cast<std::uint16_t>(views[j].at(fine.bucket(row, j)));
        result.append(std::move(array));
    }
    return result;
}

struct SequenceGuard {
    py::sequence owner;
    std::vector<py::object> items;

    explicit SequenceGuard(py::handle object) : owner(py::reinterpret_borrow<py::sequence>(object)) {
        if (!PyList_CheckExact(owner.ptr()) && !PyTuple_CheckExact(owner.ptr()))
            throw py::type_error("Plan expects model lists or tuples");
        for (auto item : owner) items.push_back(py::reinterpret_borrow<py::object>(item));
    }

    bool current() const {
        if (PyTuple_CheckExact(owner.ptr())) return true;
        if (PyList_GET_SIZE(owner.ptr()) != static_cast<Index>(items.size())) return false;
        for (Index i = 0; i < static_cast<Index>(items.size()); ++i)
            if (PyList_GET_ITEM(owner.ptr(), i) != items[i].ptr()) return false;
        return true;
    }
};

struct FieldGuard {
    py::dict owner;
    py::str key;
    py::object value;

    FieldGuard(py::dict dict, const char* field) : owner(std::move(dict)), key(field) {
        auto* raw = PyDict_GetItemWithError(owner.ptr(), key.ptr());
        if (raw) value = py::reinterpret_borrow<py::object>(raw);
        else if (PyErr_Occurred()) throw py::error_already_set();
    }

    bool current() const {
        auto* raw = PyDict_GetItemWithError(owner.ptr(), key.ptr());
        if (!raw && PyErr_Occurred()) throw py::error_already_set();
        return raw == value.ptr();
    }
};

struct FeatureGuard {
    Code array;
    std::vector<Index> values;

    FeatureGuard(py::handle object, Index width) : array(object), values(features(object, width)) {}

    bool current() {
        array.refresh();
        if (array.size != static_cast<Index>(values.size())) return false;
        for (Index i = 0; i < array.size; ++i)
            if (array.at(i) != static_cast<std::uint64_t>(values[i])) return false;
        return true;
    }
};

struct PlannedHead {
    std::vector<Level> levels;
    double intercept;
    Index table_size;
};

class ReadPlan {
    Index width, maximum_levels = 0;
    std::vector<PlannedHead> heads;
    std::vector<SequenceGuard> sequences;
    std::vector<FieldGuard> fields;
    std::vector<FeatureGuard> feature_arrays;
    std::vector<py::object> supports;

    void watch_sequence(py::handle object) {
        sequences.emplace_back(object);
    }

    void watch_features(py::handle object) {
        if (py::isinstance<py::array>(object)) feature_arrays.emplace_back(object, width);
        else watch_sequence(object);
    }

    void watch_level(py::dict level) {
        for (const char* key : {"main_features", "main_tables", "groups", "codes", "tables"})
            fields.emplace_back(level, key);
        if (level.contains("main_features")) watch_features(level["main_features"]);
        watch_sequence(level["main_tables"]);
        watch_sequence(level["groups"]);
        watch_sequence(level["codes"]);
        watch_sequence(level["tables"]);
        for (auto group : level["groups"].cast<py::sequence>()) watch_features(group);
        for (auto codes : level["codes"].cast<py::sequence>()) watch_sequence(codes);
    }

    bool current(py::sequence support_now) {
        if (static_cast<size_t>(py::len(support_now)) != supports.size()) return false;
        for (Index i = 0; i < static_cast<Index>(supports.size()); ++i) {
            py::object item = support_now[i];
            if (!item.is(supports[i])) return false;
        }
        for (const auto& guard : sequences) if (!guard.current()) return false;
        for (const auto& guard : fields) if (!guard.current()) return false;
        for (auto& guard : feature_arrays) if (!guard.current()) return false;
        return true;
    }

    static double score_head(const PlannedHead& head, const std::vector<MatrixView>& input, Index row) {
        double score = head.intercept;
        for (size_t j = 0; j < head.levels.size(); ++j) {
            const auto& level = head.levels[j];
            const auto& z = input[j];
            for (const auto& main : level.mains) score += main.values.at<double>(z.bucket(row, main.feature));
            for (const auto& group : level.groups) {
                std::uint64_t sum = 0;
                bool supported = true;
                for (size_t f = 0; f < group.features.size(); ++f) {
                    const auto bucket = z.bucket(row, group.features[f]);
                    sum += group.codes[f].at(bucket);
                    const bool present = group.support[f].at<std::uint8_t>(bucket) != 0;
                    supported = supported && present;
                }
                const double value = group.values.at<double>(address(sum, head.table_size));
                score += supported ? value : 0.0;
            }
        }
        return score;
    }

public:
    ReadPlan(py::sequence descriptors, py::sequence supports_now, Index width) : width(width) {
        if (width <= 0 || !py::len(descriptors)) throw py::value_error("Empty plan");
        for (auto support : supports_now) {
            supports.push_back(py::reinterpret_borrow<py::object>(support));
            watch_sequence(support);
        }
        auto placeholder = py::array_t<std::uint16_t>(py::array::ShapeContainer{Index(0), width});
        heads.reserve(py::len(descriptors));
        for (auto object : descriptors) {
            auto d = py::reinterpret_borrow<py::tuple>(object);
            auto levels = d[0].cast<py::sequence>();
            const Index table_size = d[2].cast<Index>();
            const Index count = py::len(levels);
            if (table_size <= 0 || table_size > 65536 || count > py::len(supports_now))
                throw py::value_error("Unsupported plan descriptor");
            watch_sequence(levels);
            heads.push_back({{}, d[1].cast<double>(), table_size});
            heads.back().levels.reserve(count);
            for (Index j = 0; j < count; ++j) {
                auto level = levels[j].cast<py::dict>();
                watch_level(level);
                heads.back().levels.emplace_back(placeholder, level, supports_now[j].cast<py::sequence>(), table_size);
            }
            if (count > maximum_levels) maximum_levels = count;
        }
    }

    py::object predict(py::sequence encoded, py::sequence supports_now) {
        // A changed identity is a cache miss. Errors in the new state are raised on rebuild.
        if (!current(supports_now)) return py::none();
        const Index count = maximum_levels > 0 ? maximum_levels : 1;
        if (py::len(encoded) < count) throw py::value_error("Missing encoded levels");
        std::vector<MatrixView> input;
        input.reserve(count);
        for (Index j = 0; j < count; ++j) {
            input.emplace_back(encoded[j], width);
            if (input.back().rows != input.front().rows) throw py::value_error("Row count mismatch");
        }
        const Index rows = input.front().rows;
        const Index columns = static_cast<Index>(heads.size());
        auto result = columns == 1 ? py::array_t<double>(rows)
                                   : py::array_t<double>(py::array::ShapeContainer{rows, columns});
        auto* out = result.mutable_data();
        for (Index h = 0; h < columns; ++h) {
            auto& head = heads[h];
            for (auto& level : head.levels) {
                for (auto& main : level.mains) main.values.refresh();
                for (auto& group : level.groups) {
                    group.values.refresh();
                    if (group.values.size != head.table_size) throw py::value_error("Changed table size");
                    for (auto& code : group.codes) code.refresh();
                    for (auto& support : group.support) support.refresh();
                }
            }
            for (Index row = 0; row < rows; ++row)
                out[row * columns + h] = score_head(head, input, row);
        }
        return result;
    }

    std::size_t descriptor_bytes() const {
        std::size_t bytes = sizeof(*this) + heads.capacity() * sizeof(PlannedHead)
            + sequences.capacity() * sizeof(SequenceGuard) + fields.capacity() * sizeof(FieldGuard)
            + feature_arrays.capacity() * sizeof(FeatureGuard) + supports.capacity() * sizeof(py::object);
        for (const auto& guard : sequences) bytes += guard.items.capacity() * sizeof(py::object);
        for (const auto& guard : feature_arrays) bytes += guard.values.capacity() * sizeof(Index);
        for (const auto& head : heads) {
            bytes += head.levels.capacity() * sizeof(Level);
            for (const auto& level : head.levels) {
                bytes += level.mains.capacity() * sizeof(Main) + level.groups.capacity() * sizeof(Group);
                for (const auto& group : level.groups)
                    bytes += group.features.capacity() * sizeof(Index) + group.codes.capacity() * sizeof(Code)
                           + group.support.capacity() * sizeof(Vector);
            }
        }
        return bytes;
    }
};
