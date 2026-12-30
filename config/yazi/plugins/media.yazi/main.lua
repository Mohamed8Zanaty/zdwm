local M = {}
function M:peek(job)
    local cache = ya.file_cache(job)
    if not cache then return end
    local out = Command("zdwm-files"):arg({ "--metadata", tostring(job.file.path), tostring(cache) }):output()
    if not out or not out.status.success then return require("file"):peek(job) end
    local area = job.area
    local lines = {}
    for line in out.stdout:gmatch("[^\n]+") do
        lines[#lines+1] = ui.printable(line)
    end
    if fs.cha(cache) and area.h > 9 then
        local parts = ui.Layout():direction(ui.Layout.VERTICAL):constraints({
            ui.Constraint.Fill(1), ui.Constraint.Length(7) }):split(area)
        ya.image_show(cache, parts[1])
        area = parts[2]
    end
    ya.preview_widget(job, ui.Text(lines):area(area):wrap(ui.Wrap.YES))
end
return M
