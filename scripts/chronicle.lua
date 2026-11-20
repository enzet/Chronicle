-- Script for Neovim to manage tasks in Chronicle project files.
-- See https://github.com/enzet/Chronicle for more information.

-- Reload it with `:source <path to Chronicle>/scripts/chronicle.lua`.

local M = {}

-- Validate date string format.
local function is_valid_date(date_str)
    if not date_str then return false end
    local year, month, day = date_str:match("^(%d%d%d%d)-(%d%d)-(%d%d)$")
    if not (year and month and day) then return false end
    return os.time({
        year = tonumber(year), month = tonumber(month), day = tonumber(day)
    }) ~= nil
end

-- Block of mockable Vim functions.

-- Notify user with a message.
function M.notify(message)
    vim.notify(message, vim.log.levels.WARN)
end

local function notify(message)
    M.notify(message)
end

-- Replace line under cursor with new line.
function M.replace(line)
    local bufnr = vim.api.nvim_get_current_buf()
    vim.api.nvim_buf_set_lines(
        bufnr,
        vim.api.nvim_win_get_cursor(0)[1] - 1,
        vim.api.nvim_win_get_cursor(0)[1],
        false,
        { line }
    )
end

-- Insert line after line under cursor.
function M.insert(line)
    local bufnr = vim.api.nvim_get_current_buf()
    vim.api.nvim_buf_set_lines(
        bufnr,
        vim.api.nvim_win_get_cursor(0)[1],
        vim.api.nvim_win_get_cursor(0)[1],
        false,
        { line }
    )
end

-- Insert line at line number.
function M.insert_at(line, line_number)
    local bufnr = vim.api.nvim_get_current_buf()
    vim.api.nvim_buf_set_lines(
        bufnr, line_number, line_number, false, { line }
    )
end

-- Move line from `from` to just before line `to` (1-based, `to` < `from`) and
-- put cursor on the moved line.
function M.move_line(from, to)
    local bufnr = vim.api.nvim_get_current_buf()
    local line = vim.api.nvim_buf_get_lines(bufnr, from - 1, from, false)[1]
    vim.api.nvim_buf_set_lines(bufnr, from - 1, from, false, {})
    vim.api.nvim_buf_set_lines(bufnr, to - 1, to - 1, false, { line })
    vim.api.nvim_win_set_cursor(0, { to, vim.api.nvim_win_get_cursor(0)[2] })
end

-- Delete line at line number (1-based).
function M.delete_line(line_number)
    local bufnr = vim.api.nvim_get_current_buf()
    vim.api.nvim_buf_set_lines(bufnr, line_number - 1, line_number, false, {})
end

-- Get all lines in the current buffer.
function M.get_all_lines()
    local bufnr = vim.api.nvim_get_current_buf()
    return vim.api.nvim_buf_get_lines(bufnr, 0, -1, false)
end

-- Get line under cursor.
function M.get_current_line()
    local bufnr = vim.api.nvim_get_current_buf()
    return vim.api.nvim_buf_get_lines(
        bufnr,
        vim.api.nvim_win_get_cursor(0)[1] - 1,
        vim.api.nvim_win_get_cursor(0)[1],
        false
    )[1]
end

-- Get line number of cursor.
function M.get_cursor_line()
    return vim.api.nvim_win_get_cursor(0)[1]
end

-- Move cursor to the beginning of line (1-based).
function M.set_cursor_line(line_number)
    vim.api.nvim_win_set_cursor(0, { line_number, 0 })
end

function M.now()
    return os.date("%H:%M")
end

-- Check whether line continues on the next line: it ends with `\`.
local function is_continued(line)
    return line ~= nil and line:match("\\%s*$") ~= nil
end

-- Get the first and the last line numbers (1-based) of the record containing
-- the line.  A record may span several lines ending with `\`.
function M.get_record_range(lines, line_number)
    local first = line_number
    while first > 1 and is_continued(lines[first - 1]) do
        first = first - 1
    end
    local last = line_number
    while last < #lines and is_continued(lines[last]) do
        last = last + 1
    end
    return first, last
end

-- Get repeat tag (`day` for `!every_day`) from a line.
local function get_repeat_tag(line)
    for part in line:gmatch("[^ ]+") do
        if part:match("^!every_(.*)$") then
            return part:match("^!every_(.*)$")
        end
    end
    return nil
end

-- Parse line with event or task.
local function parse_event_line(line)

    -- Split line into parts by spaces.
    local parts = {}
    for part in line:gmatch("[^ ]+") do
        table.insert(parts, part)
    end

    local task_marker = nil
    local importance_marker = nil
    local start_time = nil
    local end_time = nil
    local repeat_tag = nil

    local in_content = false
    local content = ""

    for i, part in ipairs(parts) do

        if in_content then
            if part ~= "" then
                content = content .. " " .. part
            end
            if part:match("^!every_(.*)$") then
                repeat_tag = part:match("^!every_(.*)$")
            end
        elseif part == "[x]" then
            task_marker = part
        elseif part == "[" then
            task_marker = "[ ]"
        elseif part == "]" then
            -- Do nothing.
        elseif part == ">>>" then
            task_marker = ">>>"
        elseif part == "<!>" then
            importance_marker = "<!>"
        elseif part == "<.>" then
            importance_marker = "<.>"
        elseif part:match("^(%d%d:%d%d)/$") then
            start_time = part:match("^(%d%d:%d%d)/$")
        elseif part:match("^/(%d%d:%d%d)$") then
            end_time = part:match("^/(%d%d:%d%d)$")
        elseif part:match("^(%d%d:%d%d)/(%d%d:%d%d)$") then
            start_time = part:match("^(%d%d:%d%d)/")
            end_time = part:match("/(%d%d:%d%d)$")
        else
            in_content = true
            content = part
        end
    end

    return {
        task_marker = task_marker,
        importance_marker = importance_marker,
        start_time = start_time,
        end_time = end_time,
        repeat_tag = repeat_tag,
        content = content
    }
end

-- Convert event to line.
function event_to_line(event)
    local line = ""
    line = line .. (event.task_marker or "   ") .. " "
    line = line .. (event.start_time or "     ")
    line = line .. ((event.start_time or event.end_time) and "/" or " ")
    line = line .. (event.end_time or "     ")
    line = line .. " " .. (event.content or "")
    return line
end

-- Process record under cursor.  The cursor is moved to the first line of the
-- record: markers and time are there.  Other lines of the record are returned
-- as `continuation`.
function M.process_line()
    local lines = M.get_all_lines()
    local first, last = M.get_record_range(lines, M.get_cursor_line())
    if first ~= M.get_cursor_line() then
        M.set_cursor_line(first)
    end
    local line = lines[first]
    local continuation = {}
    for i = first + 1, last do
        table.insert(continuation, lines[i])
    end
    local current_date = nil

    -- Search lines backwards from the current line until we find a date.
    for i = M.get_cursor_line(), 1, -1 do
        local current_line = lines[i]
        if is_valid_date(current_line) then
            current_date = current_line
            break
        end
    end

    if not current_date then
        notify("Chronicle: no valid date found above the current line")
        return
    end

    local event = parse_event_line(line)
    for _, continued in ipairs(continuation) do
        event.repeat_tag = event.repeat_tag or get_repeat_tag(continued)
    end

    return {
        event = event,
        current_date = current_date,
        continuation = continuation,
    }
end

-- Get next date.
local function get_next_date(current_date, interval)
    local year, month, day = current_date:match("(%d+)-(%d+)-(%d+)")
    local os_date = os.time({
        year = tonumber(year), month = tonumber(month), day = tonumber(day)
    })
    local new_date = os_date + interval * 86400
    return new_date
end

-- Get max day of month.
local function max_day_of_month(month)
    if month == 2 then
        return 28
    end
    if month == 4 or month == 6 or month == 9 or month == 11 then
        return 30
    end
    return 31
end

-- Get next month.
local function get_next_month(current_date)
    local year, month, day = current_date:match("(%d+)-(%d+)-(%d+)")
    local year_number = tonumber(year)
    local month_number = tonumber(month) + 1
    local day_number = tonumber(day)
    if month_number > 12 then
        month_number = 1
        year_number = year_number + 1
    end
    if day_number > max_day_of_month(month_number) then
        day_number = max_day_of_month(month_number)
    end
    local new_date = os.time({
        year = year_number, month = month_number, day = day_number
    })
    return new_date
end

-- Get next year.
local function get_next_year(current_date)
    local year, month, day = current_date:match("(%d+)-(%d+)-(%d+)")
    return os.time({
        year = tonumber(year) + 1, month = tonumber(month), day = tonumber(day)
    })
end

-- Add task to a later day according to the repeat tag (`day`, `N_days`,
-- `week`, `month`, `year`).  If `repeat_tag` is not specified, use the event's
-- repeat tag.  If `task_marker` is not specified, use `[ ]`.  Lines of
-- `continuation` are added after the task.
function M.repeat_task(
    event, current_date, repeat_tag, task_marker, continuation
)

    local lines = M.get_all_lines()

    repeat_tag = repeat_tag or event.repeat_tag
    local new_task = ("%s             %s"):format(
        task_marker or "[ ]", event.content
    )

    local next_date = nil
    if repeat_tag == "day" then
        next_date = get_next_date(current_date, 1)
    elseif repeat_tag:match("(%d+)_days") then
        next_date = get_next_date(
            current_date, tonumber(repeat_tag:match("(%d+)_days"))
        )
    elseif repeat_tag == "week" then
        next_date = get_next_date(current_date, 7)
    elseif repeat_tag == "month" then
        next_date = get_next_month(current_date)
    elseif repeat_tag == "year" then
        next_date = get_next_year(current_date)
    end

    if next_date == nil then
        notify("Chronicle: no valid repeat tag found")
        return
    end

    -- Search lines forwards for the next date.
    local found_line_number = nil
    for i = M.get_cursor_line(), #lines do
        local l = lines[i]
        if l:match("^%d%d%d%d%-%d%d%-%d%d$") then
            local year, month, day = l:match("(%d+)-(%d+)-(%d+)")
            local os_date = os.time({
                year = tonumber(year),
                month = tonumber(month),
                day = tonumber(day)
            })
            if os_date > next_date then
                -- Insert new lines with new date before `i`.
                M.insert_at(os.date("%Y-%m-%d", next_date), i - 1)
                i = i + 1
                M.insert_at("", i - 1)
                i = i + 1
                M.insert_at("", i - 1)
                found_line_number = i
                break
            end
            if os_date == next_date then
                -- Find the end of the day: the next date line or the end of
                -- the file.
                local day_end = #lines + 1
                for j = i + 1, #lines do
                    if lines[j]:match("^%d%d%d%d%-%d%d%-%d%d$") then
                        day_end = j
                        break
                    end
                end
                -- Skip trailing empty lines to insert after the last event.
                local last = day_end - 1
                while last > i and lines[last]:match("^%s*$") do
                    last = last - 1
                end
                if last == i then
                    -- Day is empty: keep one empty line after the date.
                    found_line_number = math.min(i + 2, #lines + 1)
                else
                    found_line_number = last + 1
                end
                break
            end
        end
    end

    -- If line number not found, insert new line at the end.
    if found_line_number == nil then
        M.insert_at("", #lines + 1)
        M.insert_at(os.date("%Y-%m-%d", next_date), #lines + 2)
        M.insert_at("", #lines + 3)
        found_line_number = #lines + 4
    end

    -- Insert new task.
    if found_line_number then
        M.insert_at(new_task, found_line_number - 1)
        for i, continued in ipairs(continuation or {}) do
            M.insert_at(continued, found_line_number - 1 + i)
        end
    end
end

-- Start event.
function M.start()
    local state = M.process_line()

    if not state.event then
        notify("Chronicle: no valid event found")
        return
    end

    -- Mark event as started now.
    state.event.start_time = M.now()

    M.replace(event_to_line(state.event))
end

-- Finish event. If it is a task, mark it as done.
function M.finish()
    local state = M.process_line()

    -- Mark event as finished now.
    if state.event.start_time ~= nil and state.event.end_time == nil then
        state.event.end_time = M.now()
    end

    -- If event is a task, mark it as done.
    local was_task = state.event.task_marker == "[ ]"
    if was_task then
        state.event.task_marker = "[x]"
    end

    M.replace(event_to_line(state.event))

    -- If event is a repeat, create a new identical event.  It is always added
    -- to a later day, so line numbers of the current day are not affected.
    if state.event.repeat_tag then
        M.repeat_task(
            state.event, state.current_date, nil, nil, state.continuation
        )
    end

    -- Move finished task before the first unfinished task of the day.
    if was_task then
        local lines = M.get_all_lines()
        local cursor_line = M.get_cursor_line()
        for i = cursor_line - 1, 1, -1 do
            if is_valid_date(lines[i]) then
                for j = i + 1, cursor_line - 1 do
                    if lines[j]:match("^%s*%[ %]") then
                        -- Move all lines of the record one by one.
                        for k = 0, #state.continuation do
                            M.move_line(cursor_line + k, j + k)
                        end
                        M.set_cursor_line(j)
                        break
                    end
                end
                break
            end
        end
    end
end

-- Move task to the next day without marking it as done.
function M.tomorrow()
    local state = M.process_line()
    if not state then
        return
    end
    local marker = state.event.task_marker
    if marker ~= "[ ]" and marker ~= ">>>" then
        notify("Chronicle: no planned task under the cursor")
        return
    end

    -- New task is always added to a later day, so the current line number is
    -- not affected.
    M.repeat_task(
        state.event, state.current_date, "day", marker, state.continuation
    )
    for _ = 0, #state.continuation do
        M.delete_line(M.get_cursor_line())
    end
end

-- Finish event and create a new identical event.
function M.pause()
    local state = M.process_line()
    local is_task = state.event.task_marker == "[ ]"

    -- Mark event as finished now.
    state.event.end_time = M.now()

    -- If event is a task, make it a normal event.
    if is_task then
        state.event.task_marker = nil
    end

    -- Replace current line with new line.
    M.replace(event_to_line(state.event))

    -- Insert new clean event after the last line of the record.
    state.event.start_time = nil
    state.event.end_time = nil
    if is_task then
        state.event.task_marker = "[ ]"
    end
    local last = M.get_cursor_line() + #state.continuation
    M.insert_at(event_to_line(state.event), last)
    for i, continued in ipairs(state.continuation) do
        M.insert_at(continued, last + i)
    end
end

-- Move cursor to the first planned event (`[ ]` or `>>>`).
function M.goto_first_planned()
    local lines = M.get_all_lines()
    for i, line in ipairs(lines) do
        if line:match("^%s*%[ %]") or line:match("^%s*>>>") then
            M.set_cursor_line(i)
            return
        end
    end
    notify("Chronicle: no planned events found")
end

local options = { noremap = true, silent = true }

-- If we are actually running in Neovim, not in tests.
if vim then
    vim.api.nvim_create_user_command("ChronicleDone", M.finish, {})
    vim.api.nvim_set_keymap("n", "<Space>d", ":ChronicleDone<CR>", options)

    vim.api.nvim_create_user_command("ChronicleStart", M.start, {})
    vim.api.nvim_set_keymap("n", "<Space>s", ":ChronicleStart<CR>", options)

    vim.api.nvim_create_user_command("ChroniclePause", M.pause, {})
    vim.api.nvim_set_keymap("n", "<Space>p", ":ChroniclePause<CR>", options)

    vim.api.nvim_create_user_command("ChronicleTomorrow", M.tomorrow, {})
    vim.api.nvim_set_keymap("n", "<Space>t", ":ChronicleTomorrow<CR>", options)

    vim.api.nvim_create_user_command(
        "ChronicleNextPlanned", M.goto_first_planned, {}
    )
    vim.api.nvim_set_keymap(
        "n", "<Space>n", ":ChronicleNextPlanned<CR>", options
    )
end

return M
