-- Tests for Lua Neovim script for Chronicle.
-- Run with: `lua scripts/test_chronicle.lua`.

local luaunit = require('luaunit')
local chronicle = require("chronicle")

-- Mock Vim API.
local mock_vim = {
    buffer = {},  -- Simulated buffer content.
    cursor = {1, 0},  -- Simulated cursor position.
}

-- Mock the functions that interact with Vim.

chronicle.replace = function(line)
    mock_vim.buffer[mock_vim.cursor[1]] = line
end

chronicle.insert = function(line)
    table.insert(mock_vim.buffer, mock_vim.cursor[1] + 1, line)
end

chronicle.insert_at = function(line, line_number)
    if line_number > #mock_vim.buffer then
        table.insert(mock_vim.buffer, line)
    else
        table.insert(mock_vim.buffer, line_number + 1, line)
    end
end

chronicle.move_line = function(from, to)
    local line = table.remove(mock_vim.buffer, from)
    table.insert(mock_vim.buffer, to, line)
    mock_vim.cursor = {to, mock_vim.cursor[2]}
end

chronicle.delete_line = function(line_number)
    table.remove(mock_vim.buffer, line_number)
end

chronicle.notify = function(message)
    print(message)
end

chronicle.get_all_lines = function()
    return mock_vim.buffer
end

chronicle.get_cursor_line = function()
    return mock_vim.cursor[1]
end

chronicle.get_current_line = function()
    return mock_vim.buffer[mock_vim.cursor[1]]
end

chronicle.set_cursor_line = function(line_number)
    mock_vim.cursor = {line_number, 0}
end

chronicle.now = function()
    return "12:34"
end

-- Helper to simulate cursor movement.
local function set_cursor(line, column)
    mock_vim.cursor = {line, column or 0}
end

-- Helper to get current line.
local function get_current_line()
    return mock_vim.buffer[mock_vim.cursor[1]]
end

local function compare(expected, actual)
    luaunit.assertEquals(#expected, #actual, "Buffer length mismatch")
    for i, line in ipairs(expected) do
        luaunit.assertEquals(line, actual[i], "Line " .. i .. " mismatch")
    end
end

-- Test suite
TestChronicle = {}  -- Make it global so luaunit can find it

function TestChronicle:setUp()
    -- Reset mock buffer before each test
    mock_vim.buffer = {}
end

function TestChronicle:test_start_event()
    mock_vim.buffer = {
        "2024-01-01",
        "",
        "program @chronicle"
    }
    set_cursor(3)
    chronicle.start()
    luaunit.assertEquals(
        "    12:34/      program @chronicle",
        get_current_line()
    )
end

function TestChronicle:test_start_task()
    mock_vim.buffer = {
        "2024-01-01",
        "",
        "[ ] program @chronicle"
    }
    set_cursor(3)
    chronicle.start()
    luaunit.assertEquals(
        "[ ] 12:34/      program @chronicle",
        get_current_line()
    )
end

function TestChronicle:test_finish_event()
    mock_vim.buffer = {
        "2024-01-01",
        "",
        "12:33/ program @chronicle"
    }
    set_cursor(3)
    chronicle.finish()
    luaunit.assertEquals(
        "    12:33/12:34 program @chronicle",
        get_current_line()
    )
end

function TestChronicle:test_finish_task()
    mock_vim.buffer = {
        "2024-01-01",
        "",
        "[ ] 12:33/ program @chronicle"
    }
    set_cursor(3)
    chronicle.finish()
    luaunit.assertEquals(
        "[x] 12:33/12:34 program @chronicle",
        get_current_line()
    )
end

function TestChronicle:test_finish_task_moves_before_unfinished()
    mock_vim.buffer = {
        "2024-01-01",
        "",
        "[x] 10:00/11:00 first",
        "[ ]             second",
        "[ ]             third",
        "[ ] 12:33/      fourth",
        "[ ]             fifth",
    }
    set_cursor(6)
    chronicle.finish()
    compare(
        {
            "2024-01-01",
            "",
            "[x] 10:00/11:00 first",
            "[x] 12:33/12:34 fourth",
            "[ ]             second",
            "[ ]             third",
            "[ ]             fifth",
        },
        mock_vim.buffer
    )
    luaunit.assertEquals(4, mock_vim.cursor[1])
end

function TestChronicle:test_finish_task_ignores_previous_days()
    mock_vim.buffer = {
        "2024-01-01",
        "",
        "[ ]             old",
        "",
        "2024-01-02",
        "",
        "[x]             done",
        "[ ]             task",
    }
    set_cursor(8)
    chronicle.finish()
    compare(
        {
            "2024-01-01",
            "",
            "[ ]             old",
            "",
            "2024-01-02",
            "",
            "[x]             done",
            "[x]             task",
        },
        mock_vim.buffer
    )
end

function TestChronicle:test_finish_recurring_task_moves_before_unfinished()
    mock_vim.buffer = {
        "2024-01-01",
        "",
        "[ ]             other",
        "[ ] 12:33/ program @chronicle !every_day",
    }
    set_cursor(4)
    chronicle.finish()
    compare(
        {
            "2024-01-01",
            "",
            "[x] 12:33/12:34 program @chronicle !every_day",
            "[ ]             other",
            "",
            "2024-01-02",
            "",
            "[ ]             program @chronicle !every_day",
        },
        mock_vim.buffer
    )
end

function TestChronicle:test_finish_recurring_task()
    mock_vim.buffer = {
        "2024-01-01",
        "",
        "[ ] 12:33/ program @chronicle !every_day",
    }
    set_cursor(3)

    chronicle.finish()

    compare(
        {
            "2024-01-01",
            "",
            "[x] 12:33/12:34 program @chronicle !every_day",
            "",
            "2024-01-02",
            "",
            "[ ]             program @chronicle !every_day",
        },
        mock_vim.buffer
    )
end

function TestChronicle:test_finish_recurring_task_with_future_date()
    mock_vim.buffer = {
        "2024-01-01",
        "",
        "[ ] 12:33/ program @chronicle !every_day",
        "",
        "2024-01-03",
    }
    set_cursor(3)

    chronicle.finish()

    compare(
        {
            "2024-01-01",
            "",
            "[x] 12:33/12:34 program @chronicle !every_day",
            "",
            "2024-01-02",
            "",
            "[ ]             program @chronicle !every_day",
            "",
            "2024-01-03",
        },
        mock_vim.buffer
    )
end

function TestChronicle:test_finish_recurring_task_with_month_interval()
    mock_vim.buffer = {
        "2024-01-31",
        "",
        "[ ] 12:33/ program @chronicle !every_month",
    }
    set_cursor(3)

    chronicle.finish()

    compare(
        {
            "2024-01-31",
            "",
            "[x] 12:33/12:34 program @chronicle !every_month",
            "",
            "2024-02-28",
            "",
            "[ ]             program @chronicle !every_month",
        },
        mock_vim.buffer
    )
end

function TestChronicle:test_finish_recurring_task_with_year_interval()
    mock_vim.buffer = {
        "2024-01-01",
        "",
        "[ ] 12:33/ program @chronicle !every_year",
    }
    set_cursor(3)

    chronicle.finish()

    compare(
        {
            "2024-01-01",
            "",
            "[x] 12:33/12:34 program @chronicle !every_year",
            "",
            "2025-01-01",
            "",
            "[ ]             program @chronicle !every_year",
        },
        mock_vim.buffer
    )
end

-- Run the tests
function TestChronicle:test_goto_first_planned_task()
    mock_vim.buffer = {
        "2025-01-01",
        "",
        "[x]             Done task",
        "    10:00/11:00 Event",
        "[ ]             Planned task",
        ">>>             Planned event",
    }
    set_cursor(1)
    chronicle.goto_first_planned()
    luaunit.assertEquals(5, mock_vim.cursor[1])
end

function TestChronicle:test_goto_first_planned_event()
    mock_vim.buffer = {
        "2025-01-01",
        "",
        ">>>             Planned event",
        "[ ]             Planned task",
    }
    set_cursor(4)
    chronicle.goto_first_planned()
    luaunit.assertEquals(3, mock_vim.cursor[1])
end

function TestChronicle:test_tomorrow()
    mock_vim.buffer = {
        "2025-01-01",
        "",
        "[ ]             Task",
        "[ ]             Other task",
        "",
        "2025-01-03",
    }
    set_cursor(3)
    chronicle.tomorrow()
    compare({
        "2025-01-01",
        "",
        "[ ]             Other task",
        "",
        "2025-01-02",
        "",
        "[ ]             Task",
        "",
        "2025-01-03",
    }, mock_vim.buffer)
end

function TestChronicle:test_tomorrow_existing_day()
    mock_vim.buffer = {
        "2025-01-01",
        "",
        ">>>             Event !every_week",
        "",
        "2025-01-02",
        "",
        "[ ]             Task",
    }
    set_cursor(3)
    chronicle.tomorrow()
    compare({
        "2025-01-01",
        "",
        "",
        "2025-01-02",
        "",
        "[ ]             Task",
        ">>>             Event !every_week",
    }, mock_vim.buffer)
end

function TestChronicle:test_tomorrow_ignores_non_task()
    mock_vim.buffer = {
        "2025-01-01",
        "",
        "    10:00/11:00 Event",
    }
    set_cursor(3)
    chronicle.tomorrow()
    compare({
        "2025-01-01",
        "",
        "    10:00/11:00 Event",
    }, mock_vim.buffer)
end

-- Multiline records: lines ending with `\` continue on the next line.

function TestChronicle:test_start_multiline_from_continuation()
    mock_vim.buffer = {
        "2024-01-01",
        "",
        "eat banana \\",
        "    carbs: 34 \\",
        "    protein: 2",
    }
    set_cursor(5)
    chronicle.start()
    compare(
        {
            "2024-01-01",
            "",
            "    12:34/      eat banana \\",
            "    carbs: 34 \\",
            "    protein: 2",
        },
        mock_vim.buffer
    )
end

function TestChronicle:test_finish_multiline_recurring_task()
    mock_vim.buffer = {
        "2024-01-01",
        "",
        "[ ]             other",
        "[ ] 12:33/ program @chronicle \\",
        "    !every_day",
    }
    set_cursor(5)
    chronicle.finish()
    compare(
        {
            "2024-01-01",
            "",
            "[x] 12:33/12:34 program @chronicle \\",
            "    !every_day",
            "[ ]             other",
            "",
            "2024-01-02",
            "",
            "[ ]             program @chronicle \\",
            "    !every_day",
        },
        mock_vim.buffer
    )
end

function TestChronicle:test_tomorrow_multiline()
    mock_vim.buffer = {
        "2025-01-01",
        "",
        "[ ]             Task \\",
        "    with @alice",
        "[ ]             Other task",
        "",
        "2025-01-03",
    }
    set_cursor(4)
    chronicle.tomorrow()
    compare({
        "2025-01-01",
        "",
        "[ ]             Other task",
        "",
        "2025-01-02",
        "",
        "[ ]             Task \\",
        "    with @alice",
        "",
        "2025-01-03",
    }, mock_vim.buffer)
end

function TestChronicle:test_pause_multiline()
    mock_vim.buffer = {
        "2024-01-01",
        "",
        "    12:00/      program \\",
        "    @chronicle",
        "    13:00/      walk",
    }
    set_cursor(3)
    chronicle.pause()
    compare(
        {
            "2024-01-01",
            "",
            "    12:00/12:34 program \\",
            "    @chronicle",
            "                program \\",
            "    @chronicle",
            "    13:00/      walk",
        },
        mock_vim.buffer
    )
end

function TestChronicle:test_record_range()
    local lines = { "a \\", "b \\", "c", "d" }
    luaunit.assertEquals({ chronicle.get_record_range(lines, 2) }, { 1, 3 })
    luaunit.assertEquals({ chronicle.get_record_range(lines, 4) }, { 4, 4 })
end

luaunit.LuaUnit.verbosity = 2  -- Add verbosity for better output
os.exit(luaunit.LuaUnit.run()) 