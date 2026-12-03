CREATE TABLE produtos (
    id integer PRIMARY KEY, nome text NOT NULL, perfil text NOT NULL,
    descricao text NOT NULL, preco numeric(10,2) NOT NULL CHECK (preco > 0)
);
CREATE TABLE pedidos (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    criado_em timestamptz NOT NULL DEFAULT now(), total numeric(12,2) NOT NULL, confirmacao uuid UNIQUE
);
CREATE TABLE pedido_itens (
    pedido_id bigint REFERENCES pedidos, produto_id integer REFERENCES produtos,
    quantidade integer NOT NULL CHECK (quantidade > 0), valor_unitario numeric(10,2) NOT NULL,
    PRIMARY KEY (pedido_id, produto_id)
);
INSERT INTO produtos VALUES
    (1, 'Planalto Clássico', 'Chocolate e castanhas', 'Encorpado, com acidez suave e final doce.', 39.90),
    (2, 'Serra do Periperi', 'Frutas amarelas e mel', 'Doçura presente e acidez equilibrada.', 46.90),
    (3, 'Reserva do Sudoeste', 'Cacau e frutas vermelhas', 'Aromático, com final longo e marcante.', 54.90);
