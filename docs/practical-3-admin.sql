-- №3 практикалық жұмыс. DalaCarbon дерекқорына қосылып, сынақ аккаунтының логинін қойыңыз.
UPDATE users SET role = 'admin' WHERE LOWER(username) = LOWER('practical3_admin')
RETURNING id, username, role;

-- Қорғауда пайдаланушының аты мен рөлі PostgreSQL-ден оқылатынын көрсетеді.
SELECT id, COALESCE(full_name, username) AS name, role FROM users ORDER BY id;
