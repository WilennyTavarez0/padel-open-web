/*
  Esquema inicial de Padel Open para Microsoft SQL Server.
  Ejecuta este archivo una sola vez en la base seleccionada antes de iniciar el sistema.
*/
CREATE TABLE dbo.Jugador (
    JugadorId INT IDENTITY(1,1) NOT NULL CONSTRAINT PK_Jugador PRIMARY KEY,
    Cedula NVARCHAR(20) NOT NULL CONSTRAINT UQ_Jugador_Cedula UNIQUE,
    NombreCompleto NVARCHAR(150) NOT NULL,
    Telefono NVARCHAR(30) NOT NULL,
    Correo NVARCHAR(254) NOT NULL,
    Direccion NVARCHAR(250) NULL,
    LigaClub NVARCHAR(120) NULL,
    Activo BIT NOT NULL CONSTRAINT DF_Jugador_Activo DEFAULT (1),
    FechaCreacion DATETIME2 NOT NULL CONSTRAINT DF_Jugador_FechaCreacion DEFAULT (SYSUTCDATETIME())
);

CREATE TABLE dbo.Torneo (
    TorneoId INT IDENTITY(1,1) NOT NULL CONSTRAINT PK_Torneo PRIMARY KEY,
    Nombre NVARCHAR(150) NOT NULL,
    Anio SMALLINT NOT NULL,
    FechaInicio DATE NULL,
    FechaFin DATE NULL,
    Estado NVARCHAR(20) NOT NULL CONSTRAINT DF_Torneo_Estado DEFAULT (N'Planificado'),
    CONSTRAINT CK_Torneo_Estado CHECK (Estado IN (N'Planificado', N'Activo', N'Finalizado'))
);

CREATE TABLE dbo.ParticipacionTorneo (
    ParticipacionId INT IDENTITY(1,1) NOT NULL CONSTRAINT PK_ParticipacionTorneo PRIMARY KEY,
    JugadorId INT NOT NULL,
    TorneoId INT NOT NULL,
    Genero NVARCHAR(12) NOT NULL,
    Division NVARCHAR(8) NOT NULL,
    LigaClub NVARCHAR(120) NULL,
    Companero NVARCHAR(150) NULL,
    TallaCamiseta NVARCHAR(5) NULL,
    FechaInscripcion DATETIME2 NOT NULL CONSTRAINT DF_Participacion_Fecha DEFAULT (SYSUTCDATETIME()),
    Estado NVARCHAR(15) NOT NULL CONSTRAINT DF_Participacion_Estado DEFAULT (N'Activa'),
    CONSTRAINT FK_Participacion_Jugador FOREIGN KEY (JugadorId) REFERENCES dbo.Jugador(JugadorId),
    CONSTRAINT FK_Participacion_Torneo FOREIGN KEY (TorneoId) REFERENCES dbo.Torneo(TorneoId),
    CONSTRAINT CK_Participacion_Genero CHECK (Genero IN (N'Masculino', N'Femenino')),
    CONSTRAINT CK_Participacion_Division CHECK (Division IN (N'2da', N'3era', N'4ta', N'5ta')),
    CONSTRAINT CK_Participacion_Talla CHECK (TallaCamiseta IS NULL OR TallaCamiseta IN (N'XS', N'XL', N'XXL')),
    CONSTRAINT CK_Participacion_Estado CHECK (Estado IN (N'Pendiente', N'Activa', N'Cancelada', N'Finalizada')),
    CONSTRAINT UQ_Participacion_Torneo UNIQUE (JugadorId, TorneoId, Genero, Division)
);

CREATE TABLE dbo.Partido (
    PartidoId INT IDENTITY(1,1) NOT NULL CONSTRAINT PK_Partido PRIMARY KEY,
    TorneoId INT NOT NULL,
    Genero NVARCHAR(12) NOT NULL,
    Division NVARCHAR(8) NOT NULL,
    Ronda NVARCHAR(50) NULL,
    EquipoLocal NVARCHAR(150) NOT NULL,
    EquipoVisitante NVARCHAR(150) NOT NULL,
    FechaHora DATETIME2 NOT NULL,
    Cancha NVARCHAR(80) NOT NULL,
    Estado NVARCHAR(15) NOT NULL CONSTRAINT DF_Partido_Estado DEFAULT (N'Programado'),
    MarcadorLocal NVARCHAR(30) NULL,
    MarcadorVisitante NVARCHAR(30) NULL,
    Ganador NVARCHAR(150) NULL,
    CONSTRAINT FK_Partido_Torneo FOREIGN KEY (TorneoId) REFERENCES dbo.Torneo(TorneoId),
    CONSTRAINT CK_Partido_Estado CHECK (Estado IN (N'Programado', N'En curso', N'Finalizado', N'Suspendido', N'Cancelado'))
);

CREATE TABLE dbo.Cargo (
    CargoId INT IDENTITY(1,1) NOT NULL CONSTRAINT PK_Cargo PRIMARY KEY,
    ParticipacionId INT NOT NULL,
    Concepto NVARCHAR(30) NOT NULL,
    Monto DECIMAL(10,2) NOT NULL,
    CONSTRAINT FK_Cargo_Participacion FOREIGN KEY (ParticipacionId) REFERENCES dbo.ParticipacionTorneo(ParticipacionId),
    CONSTRAINT CK_Cargo_Concepto CHECK (Concepto IN (N'Inscripcion', N'Camiseta', N'Otro')),
    CONSTRAINT CK_Cargo_Monto CHECK (Monto >= 0)
);

CREATE TABLE dbo.Pago (
    PagoId INT IDENTITY(1,1) NOT NULL CONSTRAINT PK_Pago PRIMARY KEY,
    CargoId INT NOT NULL,
    Monto DECIMAL(10,2) NOT NULL,
    Fecha DATETIME2 NOT NULL CONSTRAINT DF_Pago_Fecha DEFAULT (SYSUTCDATETIME()),
    Metodo NVARCHAR(30) NULL,
    Referencia NVARCHAR(100) NULL,
    Estado NVARCHAR(15) NOT NULL CONSTRAINT DF_Pago_Estado DEFAULT (N'Pendiente'),
    CONSTRAINT FK_Pago_Cargo FOREIGN KEY (CargoId) REFERENCES dbo.Cargo(CargoId),
    CONSTRAINT CK_Pago_Monto CHECK (Monto > 0),
    CONSTRAINT CK_Pago_Estado CHECK (Estado IN (N'Pendiente', N'Validado', N'Rechazado'))
);
GO
/*
  Catálogo exacto de divisiones solicitado: cuatro ramas por género.
  Verificable también desde el formulario de inscripción.
*/
CREATE VIEW dbo.vw_CategoriasPadel AS
SELECT Genero, Division
FROM (VALUES
    (N'Masculino', N'2da'), (N'Masculino', N'3era'),
    (N'Masculino', N'4ta'), (N'Masculino', N'5ta'),
    (N'Femenino', N'2da'), (N'Femenino', N'3era'),
    (N'Femenino', N'4ta'), (N'Femenino', N'5ta')
) AS Categorias(Genero, Division);

CREATE TABLE dbo.Patrocinador (
    PatrocinadorId INT IDENTITY(1,1) NOT NULL CONSTRAINT PK_Patrocinador PRIMARY KEY,
    Nombre NVARCHAR(120) NOT NULL,
    LogoRuta NVARCHAR(300) NOT NULL,
    Orden INT NOT NULL CONSTRAINT DF_Patrocinador_Orden DEFAULT (0),
    Publicado BIT NOT NULL CONSTRAINT DF_Patrocinador_Publicado DEFAULT (1),
    Creado DATETIME2 NOT NULL CONSTRAINT DF_Patrocinador_Creado DEFAULT (SYSUTCDATETIME())
);

CREATE TABLE dbo.Fotografia (
    FotografiaId INT IDENTITY(1,1) NOT NULL CONSTRAINT PK_Fotografia PRIMARY KEY,
    TorneoId INT NULL,
    Titulo NVARCHAR(150) NOT NULL,
    ArchivoRuta NVARCHAR(300) NOT NULL,
    Album NVARCHAR(100) NULL,
    FechaFotografia DATE NOT NULL CONSTRAINT DF_Fotografia_Fecha DEFAULT (CONVERT(date, GETDATE())),
    Orden INT NOT NULL CONSTRAINT DF_Fotografia_Orden DEFAULT (0),
    Publicada BIT NOT NULL CONSTRAINT DF_Fotografia_Publicada DEFAULT (1),
    Creado DATETIME2 NOT NULL CONSTRAINT DF_Fotografia_Creado DEFAULT (SYSUTCDATETIME()),
    CONSTRAINT FK_Fotografia_Torneo FOREIGN KEY (TorneoId) REFERENCES dbo.Torneo(TorneoId)
);

CREATE INDEX IX_Partido_Calendario ON dbo.Partido (TorneoId, FechaHora, Estado);
CREATE INDEX IX_Patrocinador_Carrusel ON dbo.Patrocinador (Publicado, Orden);
CREATE INDEX IX_Fotografia_Galeria ON dbo.Fotografia (Publicada, Orden, FechaFotografia DESC);
