--- @sync entry
local M = {}
local root = os.getenv("ZDWM_PICKER")
local mode = os.getenv("ZDWM_PICK_MODE")
local multi = os.getenv("ZDWM_PICK_MULTI") == "1"
local suggested = os.getenv("ZDWM_PICK_NAME")

local function notify(msg)
    ya.notify { title = "File picker", content = msg, timeout = 3 }
end

local function eligible(file)
    return file and mode ~= "save" and file.cha.is_dir == (mode == "folder")
end

function M:setup()
    local file = assert(io.open(root .. "/labels", "rb"))
    self.labels = {}
    for label in file:read("*a"):gmatch("[^%z]+") do
        table.insert(self.labels, label)
    end
    file:close()
    self.index = #self.labels > 0 and 1 or 0
    local picker = self
    function Header:count()
        local filter = #picker.labels > 0 and (" F6 " .. (picker.labels[picker.index] or "All types") .. " ") or ""
        local count = mode == "save" and suggested or (#self._tab.selected .. " selected")
        return ui.Line { filter, ui.Span(" " .. ui.truncate(count, { max = 24 }) .. " "):style(th.mgr.count_selected) }
    end
    function Status:redraw()
        local hint = "Enter Select"
        if mode == "folder" then hint = "Enter Open · Ctrl+Enter Choose" end
        if mode == "save" then hint = "Enter Open/Name · Ctrl+Enter Save As" end
        if multi then hint = hint .. " · Space Mark" end
        if self._area.w < #hint + 14 then
            hint = mode == "file" and "Enter Select" or "Ctrl+Enter Choose"
        end
        hint = hint .. " · Esc Cancel"
        if self._area.w > #hint + 25 then hint = hint .. "   F9 Places · F1 Help" end
        return { ui.Text(" " .. hint):area(self._area):style(th.status.overall) }
    end
    -- Keep mouse navigation, but never let the default right click call open.
    function Entity:click(event, up)
        if up or event.is_middle then return end
        ya.emit("reveal", { self._file.url })
        if event.is_right then
            if self._file.cha.is_dir then ya.emit("enter", {})
            elseif eligible(self._file) then ya.emit("plugin", { "picker", "toggle" }) end
        end
    end
    assert(io.open(root .. "/ready", "w")):close()
end

local function submit(paths, index, replace)
    local intent = assert(io.open(root .. "/intent", "wb"))
    assert(intent:write(tostring(index), "\0", replace and "yes" or "no", "\0", table.concat(paths, "\0")))
    assert(intent:close())
    if index > 0 then
        local status = Command("zdwm"):arg({ "picker", "check" }):status()
        if not status or not status.success then
            return notify("File type mismatch. Press F6 to change type.")
        end
    end
    local urls = {}
    for i, path in ipairs(paths) do urls[i] = Url(path) end
    ya.emit("open", urls)
end

local function save(cwd, name, index)
    local value, event = ya.input {
        title = "Save As • filename", value = name, pos = { "center", w = 60 },
    }
    if event ~= 1 then return end
    if value == "" or value == "." or value == ".." or value:find("/") then
        return notify("Enter a filename in the current directory")
    end
    local target = Url(cwd):join(value)
    local existing = fs.cha(target)
    if existing then
        if existing.is_dir then return notify("That name is a directory") end
        if not ya.confirm {
            pos = { "center", w = 60, h = 6 },
            title = ui.Line("Replace existing file?"):style(th.confirm.title),
            body = ui.Text(ui.printable(value) .. "\n\nY Replace     N / Esc Back"),
        } then return end
    end
    submit({ tostring(target) }, index, existing ~= nil)
end

function M:entry(job)
    local op, tab = job.args[1], cx.active
    local h = tab.current.hovered
    if op == "preview" then
        local ratio = rt.mgr.ratio
        rt.mgr.ratio = ratio[3] > 0 and {16, 84, 0} or {16, 42, 42}
        return ui.render()
    elseif op == "filter" then
        self.index = (self.index + 1) % (#self.labels + 1)
        return ui.render()
    elseif op == "toggle" then
        if not eligible(h) then return end
        local was = h:is_selected()
        if not multi then ya.emit("escape", { select = true }) end
        if multi or not was then ya.emit("toggle", {}) end
        if multi then ya.emit("arrow", { 1 }) end
        return
    elseif op == "all" then
        if not multi then return end
        local items = { state = "on" }
        for _, file in ipairs(tab.current.files) do
            if eligible(file) then items[#items+1] = file end
        end
        if #items > 0 then ya.emit("toggle_all", items) end
        return
    elseif op == "enter" and h and h.cha.is_dir then
        return ya.emit("enter", {})
    end
    local cwd, index = tostring(tab.current.cwd.path), self.index
    if mode == "save" then
        local name = suggested
        if name == "" and h and not h.cha.is_dir then name = h.name end
        return ya.async(function() save(cwd, name, index) end)
    end
    local paths = {}
    for _, file in pairs(tab.selected) do paths[#paths+1] = tostring(file.url.path) end
    if #paths == 0 then
        if mode == "folder" and op == "confirm" then paths[1] = cwd
        elseif eligible(h) then paths[1] = tostring(h.url.path)
        else return notify("Choose a " .. mode) end
    end
    ya.async(function() submit(paths, index, false) end)
end
return M
