# Reads the created secrets that this container has, then starts the program.
set -a
for file in /secrets/langfuse/keys.env /secrets/app/app.env; do
  [ -f "$file" ] && . "$file"
done
set +a
exec "$@"
