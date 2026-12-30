--- @sync entry
local M = {}
local function message(text)
    ya.notify { title = "Files", content = text, timeout = 3 }
end

function M:entry(job)
    local op, cwd = job.args[1], cx.active.current.cwd
    local h = cx.active.current.hovered
    local queue = os.getenv("ZDWM_QUEUE")
    if op == "open" then
        ya.emit(h and h.cha.is_dir and "enter" or "open", {})
    elseif op == "open-with" then
        if not h then return end
        if tostring(h.url):sub(1, 1) == "/" then
            ya.emit("shell", { "zdwm-files --open-with %h", block = true })
        else
            ya.emit("open", { interactive = true })
        end
    elseif op == "copy" or op == "cut" or op == "clear" then
        if queue then os.remove(queue) end
        ya.emit(op == "clear" and "unyank" or "yank", { cut = op == "cut" })
    elseif op == "paste" then
        local pending = queue and io.open(queue, "r")
        if pending then
            pending:close()
            ya.emit("shell", { "zdwm-files --extract", block = true })
        else
            ya.emit("paste", {})
        end
    elseif op == "parent" or op == "preview" or op == "expand" then
        local r = { rt.mgr.ratio[1], rt.mgr.ratio[2], rt.mgr.ratio[3] }
        if op == "expand" then
            if self.saved then r, self.saved = self.saved, nil
            else self.saved, r = r, { 0, 1, 4 } end
        else
            self.saved = nil
            local i = op == "parent" and 1 or 3
            if r[i] > 0 then self[op], r[i] = r[i], 0
            else r[i] = self[op] or (i == 1 and 16 or 42) end
        end
        rt.mgr.ratio = r
        ui.render()
    elseif op == "close" then
        if #cx.tabs == 1 then return message("Last tab kept open. Press q to quit.") end
        self.closed = self.closed or {}
        table.insert(self.closed, tostring(cwd))
        if #self.closed > 32 then table.remove(self.closed, 1) end
        ya.emit("close", {})
    else
        local target = tostring(cwd)
        if op == "reopen" then
            target = table.remove(self.closed or {})
            if not target then return message("No recently closed folders") end
        elseif op == "folder" then
            if not h or not h.cha.is_dir then return message("Choose a directory") end
            target = tostring(h.url)
        elseif op == "home" or (op == "new" and os.getenv("ZDWM_NEW_TAB") == "Home") then
            target = os.getenv("HOME")
        end
        if #cx.tabs >= 9 then
            message("Nine tabs full. Opening another window.")
            ya.async(function() Command("zdwm-files"):arg({ "--window", target }):status() end)
        elseif op == "duplicate" then
            ya.emit("tab_create", { current = true })
        else
            ya.emit("tab_create", { target, raw = true })
        end
    end
end
return M
