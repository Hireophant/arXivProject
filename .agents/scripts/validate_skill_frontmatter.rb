#!/usr/bin/env ruby
# Validate portable frontmatter types without executing any installed skill.
require 'yaml'
require 'date'

default_root = File.expand_path('../skills', __dir__)
paths = if ARGV.empty?
          Dir.glob(File.join(default_root, '**', 'SKILL.md')).sort
        else
          ARGV.flat_map { |p| File.directory?(p) ? Dir.glob(File.join(p, '**', 'SKILL.md')) : [p] }.sort
        end
abort 'No SKILL.md files found' if paths.empty?

errors = []
names = {}
paths.each do |path|
  begin
    match = File.read(path, encoding: 'UTF-8').match(/\A---[ \t]*\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|\z)/m)
    raise 'Missing YAML frontmatter' unless match
    data = YAML.safe_load(match[1], permitted_classes: [Date, Time], aliases: true)
    raise 'Frontmatter must be a mapping' unless data.is_a?(Hash)
    name = data['name']
    raise 'name must be a lowercase hyphenated string, at most 64 characters' unless
      name.is_a?(String) && name.length <= 64 && name.match?(/\A[a-z0-9]+(?:-[a-z0-9]+)*\z/)
    raise 'name must match the skill folder' unless name == File.basename(File.dirname(path))
    raise 'description must be a nonempty string' unless
      data['description'].is_a?(String) && !data['description'].strip.empty?
    # Valid YAML alone is insufficient: Antigravity decodes this into a struct.
    raise 'metadata must be a YAML mapping, not a JSON string or another scalar' if
      data.key?('metadata') && !data['metadata'].is_a?(Hash)
    %w[license compatibility].each do |key|
      raise "#{key} must be a string" if data.key?(key) && !data[key].is_a?(String)
    end
    if data.key?('allowed-tools')
      tools = data['allowed-tools']
      raise 'allowed-tools must be a string or a list of strings' unless
        tools.is_a?(String) || (tools.is_a?(Array) && tools.all? { |tool| tool.is_a?(String) })
    end
    raise "Duplicate name (also in #{names[name]})" if names.key?(name)
    names[name] = path
  rescue StandardError => e
    errors << "#{path}: #{e.message}"
  end
end

unless errors.empty?
  warn errors.join("\n")
  abort "FAIL: #{errors.length} of #{paths.length} skill frontmatters"
end
puts "PASS: #{paths.length} skill frontmatters; valid YAML, field types and unique names"
