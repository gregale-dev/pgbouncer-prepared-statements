# ActiveRecord prepares every query with binds (prepared_statements: true).
# Fix for PgBouncer in transaction mode: prepared_statements: false
# (in database.yml, or ?prepared_statements=false in DATABASE_URL).
require "json"
require "active_record"

mode = ENV.fetch("MODE", "default")
url = ENV.fetch("DATABASE_URL")
url += "?prepared_statements=false" if mode == "fixed"
ActiveRecord::Base.establish_connection("#{url}#{url.include?("?") ? "&" : "?"}pool=8")

class Item < ActiveRecord::Base; end

ok = errors = 0
first = ""
lock = Mutex.new
threads = 8.times.map do |w|
  Thread.new do
    50.times do |i|
      begin
        ActiveRecord::Base.connection_pool.with_connection { Item.find_by(id: (w * 50 + i) % 100 + 1) }
        lock.synchronize { ok += 1 }
      rescue => e
        lock.synchronize do
          errors += 1
          first = e.message.lines.first.to_s.strip if first.empty?
        end
      end
    end
  end
end
threads.each(&:join)
puts JSON.generate(driver: "activerecord", mode: mode, ok: ok, errors: errors, first_error: first)
